# The word ranking is computed by the database

Every figure below is marked. EXECUTED means a probe in `probes/` ran it and its output is saved beside it. READ means it was read in source, documentation or a search result. INFERRED means it was worked out from an executed figure by a stated law.

## The answer

Word ranking can be computed inside Postgres, on versions 15 to 19, with no extension beyond the pgvector that vfs already requires. One statement returns the statistics and `k` ranked rows. The host never holds a posting. EXECUTED

The shape that does it stores a word's postings as sparse vectors, one row for each range of 16,000 chunk numbers. Postgres adds those vectors a range at a time. That turns 30,000,000 postings into about 19,000 vector additions, and no row is made for a posting that cannot rank.

One requirement is not met in full, and it is the cost of a search made only of common words. Three words that each stand in one chunk in ten cost 3.8 seconds of one core at 100,000,000 chunks, and 5.8 seconds after a night's changes. EXECUTED. Memory stays at 27 MB and the search stops at its deadline, so it is bounded. But the time grows with the corpus and with the number of common words. About ten such words would pass the 10 second wall. INFERRED

SQLite has no server, so its counterpart is a compiled kernel in the same process that reads today's blocks a range at a time. It gives the same rows, the same scores and the same ties, and the process peaks at 18 MB at 100,000,000 chunks. EXECUTED

The recommendation is to build this shape. The largest single saving left is not in the database: it is asking for fewer than 1,000 chunks.

## The question

`search` ranks chunks by BM25, a score that adds up, for each word asked for, how rare the word is and how often the chunk holds it. Today the host's Python process fetches the word's postings (one entry for each chunk holding the word) and adds them in a hash map. The question is whether the database can do that adding, so the host receives about `k` rows, and whether that holds at the reference deployment of 100,000,000 chunks.

Today's cost at that size, for three common words and `k` = 1,000: 233,078 blocks and 119.5 MB fetched, a host process that peaks at 1,274 MB, and 9.8 seconds. EXECUTED, `probes/06-today-in-the-host`

## What was read

- In this repository: the standing rules in `AGENTS.md`, the studies of 2026-04-20, 2026-07-14 and 2026-08-26 under `context/research/`, part 4 of the plan of 2026-12-25, the evaluation of pull request 140, and the lexical, search, rights, fresh-row and ranking-test code.
- Reference clones, refreshed on 2026-12-30 and studied only: postgres `c2d4d39` (2026-12-30, PostgreSQL licence), sqlite `ad7e236` (2026-12-30, public domain), pg_textsearch `6563d89` (2026-12-29, PostgreSQL licence), paradedb `d43975a` (2026-12-30, AGPL-3.0), VectorChord-bm25 `14fc2a3` (2026-04-28, AGPLv3 or ELv2), pg_bestmatch.rs `0a3b574` (2024-11-05), tantivy `472077a` (2026-12-23), lucene `3c918ae` (2026-12-30).
- The rulings of 2026-12-30 were available only as the brief restates them. No pushed branch holds their text. If they say more than the brief does, the table of requirements must be read again against them.

## How it was measured

- **Servers.** Postgres 15 and 19 in containers with pgvector 1.0.0, 2 GB of shared buffers and `work_mem` at 4 MB, on a shared machine of four cores. Correctness also ran on Postgres 16, 17 and 18, and on pgvector 0.8.0 and 0.8.2.
- **Made corpora** of 1,000,000, 10,000,000 and 100,000,000 chunks. Chunk lengths follow the lengths measured in a real store. They hold only the words the queries ask for: three words in one chunk in ten, one in a hundred, one in a thousand, and one word of about a hundred chunks. The largest corpus was built whole, so its figures are EXECUTED and not projected.
- **A real corpus** of 92,278 chunks and 9,053,495 postings with its full vocabulary, cut from the reference clones and indexed by vfs. It also exists with four partial passes over 1,034 changed files.
- **The golden corpus** of `tests/ranking/`: 1,540 chunks and 40 queries.
- **Clocks** are given only beside counts. Repeated runs differed by up to 40%, because two servers were measured at once on four shared cores.

## The recommended shape

**What is stored.** Chunk numbers are cut into ranges of 16,000, which is the longest vector pgvector stores. For each range there is one row of chunk lengths. For each word of many postings there is one row a range, a sparse vector that holds, at each chunk's position, the word's count there and an upper bound of its weight. A word of few postings has one row a segment with two arrays. A segment is the base or one partial pass. A table of files gives each file's first and last chunk number and the words that stand before it.

**What a search does.** One function, `rank_words`, does four things.

1. It turns the caller's path ranges into intervals of chunk numbers, two index seeks for each path range.
2. It counts the statistics over those intervals: chunks and words by subtraction, and each word's chunk count from stored counts where a range is read whole, or by counting bits where it is not.
3. It visits the ranges from the best bound to the worst. In each it adds the words' vectors, compares the sum with the k-th best score so far, and gets a bit for each chunk that could still rank. It drops the bits of unreadable and dead chunks.
4. It scores the few chunks left exactly, in whole numbers, and keeps the best `k`. It stops when no range left can reach the k-th score.

**Why the answer is the same everywhere.** The vectors hold bounds, which are only used to throw chunks away. The scores that decide the order are whole numbers of 2^-32, one a word, so the order of adding cannot change them. The logarithm is rounded to 2^-20, so two systems' mathematics libraries give the same number.

**SQLite.** Today's block table stays. Each word gains a list of its blocks' first numbers and bounds, and each range a row of lengths. A Rust kernel reads the blocks of 16 ranges at a time and scores with the same whole numbers.

## The nine requirements

"Ranges" is the recommended shape. "Rows" is one row a posting, grouped by the engine. "Arrays" is a block of postings a row, unnested by one statement. "Arrays in steps" is the same over 160,000 chunk numbers at a time. The words are the three common ones and `k` is 1,000 unless a cell says otherwise.

| Requirement | Ranges, Postgres | Ranges, SQLite kernel | Rows | Arrays | Arrays in steps | GIN, FTS5 | Third-party |
|---|---|---|---|---|---|---|---|
| 1. Rows to the host | Met: `k` + 1 | Met in memory: the process peaks at 18 MB, and reads blocks it does not keep | Met: `k` | Met: `k` | Met: `k` | Met: `k` | Met, READ |
| 2. Server cost at 100,000,000 chunks | Bounded in memory (27 MB) and cancellable (501 ms for a 500 ms limit). Time not bounded: 3.8 s, 5.8 s after a night | Bounded in memory. 1.5 s | Not met: 31.2 s, 2,927 MB temporary | Not met: 3.7 s and 309 MB temporary at a tenth of the size | Memory met. 1.8 s at a tenth of the size | Not met: visits 89% of chunks | Not measured |
| 3. Same answer on both engines | Met: 160 of 160 golden searches on each of 15 to 19, all real-corpus cases | Met: 160 of 160, and 100 of 100 | Met with whole-number weights | Met with whole-number weights | Met with whole-number weights | Not met: 4 and 0 of the right ten | Not met: no SQLite form |
| 4. Stable plans | Met: one plan, pages within 0.5% at scale before and after `ANALYZE` | Met: the kernel names its seeks | Same answer and plan, temporary bytes 309 and 233 MB | Not met: the plan changes | Not measured | Not measured | Not measured |
| 5. Statistics of the visible set | Met: 80 of 80 searches identical with two hidden trees removed | Met: 80 of 80 | Not measured | Not measured | Not measured | Not met | Not met, READ |
| 6. Statements for 1, 1,000 and 10,000 grants | Met: 1, 1 and 1 | Not met as written: 48, 567 and 715 inside the process, at 10,000,000 chunks | Not measured | Not measured | Not measured | Not met | Not met |
| 7. Bytes a posting | 16.2 against today's 17.9 on the real corpus. About 40% more than today at scale, INFERRED | Today's blocks, one bound a block more | 76 with the index | 9.7 | 9.7 | 27.0 with the counts, 7.2 | Not measured |
| 7. Base, passes and dead numbers together | Met: 100 passes and 1,050,000 dead files | Met on the real corpus: 4 passes | Not measured | Not measured | Not measured | Not met | Their own, READ |
| 8. Statement size and locks | Met: one statement, arrays as parameters, only the lock every read takes | Met: 16 ranges a statement. Locks not measured | Met | Met | Met | Met | Not measured |
| 9. Deployability | Met: pgvector 0.8.0, 0.8.2 and 1.0.0 | The crate vfs already ships | Met | Met | Met | Met | Not met |

## The recommended shape in numbers

EXECUTED, Postgres 19, one caller who reads everything, 100,000,000 chunks just rebuilt, one statement each. `probes/07-the-whole-design/what_it_costs_output.txt` holds every line, Postgres 15 included.

| Words | k | Rows to the host | Ranges visited | Chunks scored | Pages | Temporary MB | Backend peak MB | Time |
|---|---|---|---|---|---|---|---|---|
| One rare | 10 | 11 | 19 | 20 | 270 | 0.0 | 7.2 | 11 ms |
| One rare | 1,000 | 108 | 106 | 107 | 1,140 | 0.0 | 7.4 | 29 ms |
| One common | 10 | 11 | 12 | 47 | 485 | 0.3 | 9.9 | 28 ms |
| One common | 1,000 | 1,001 | 1,269 | 13,800 | 32,343 | 0.3 | 10.2 | 439 ms |
| One rare, two common | 10 | 11 | 49 | 64 | 1,461 | 0.8 | 11.8 | 68 ms |
| One rare, two common | 1,000 | 1,001 | 6,250 | 15,787 | 173,515 | 0.8 | 11.9 | 2.0 s |
| One in 1,000, two common | 10 | 11 | 5,893 | 117 | 111,184 | 1.0 | 14.5 | 1.7 s |
| One in 1,000, two common | 1,000 | 1,001 | 6,250 | 14,573 | 186,866 | 1.0 | 14.4 | 2.5 s |
| Three common | 10 | 11 | 6,250 | 197 | 148,508 | 1.0 | 14.4 | 1.7 s |
| Three common | 1,000 | 1,001 | 6,250 | 16,182 | 246,789 | 1.0 | 14.4 | 3.8 s |

**The laws.** Pages and time follow the ranges visited times the words. Ranges are the corpus divided by 16,000. A rare word visits only the ranges it stands in. One common word stops early, because its best ranges come first. Several common words visit every range, because their bounds are close together. The chunks scored exactly follow `k` and barely the corpus: 8,703, 12,351 and 16,182 at 1, 10 and 100 million chunks. Memory is a constant plus about 1 KB a range for three words.

| Three common words, `k` = 1,000 | 1,000,000 | 10,000,000 | 100,000,000 |
|---|---|---|---|
| Ranges visited | 63 | 625 | 6,250 |
| Pages | 3,509 | 34,877 | 246,789 |
| Milliseconds | 82 | 405 | 3,818 |
| Backend peak, MB | 8.2 | 8.8 | 14.4 |

**Callers and changes.** A day is 50,000 changed files in 40 passes. A night is 1,050,000 changed files in 100 passes. Both leave dead numbers in every range of the base. Three common words, `k` = 1,000, Postgres 19. EXECUTED

| Caller | Just rebuilt | After a day | After a night |
|---|---|---|---|
| Reads everything | 3.8 s, 246,789 pages | 4.5 s, 420,720 pages | 5.8 s, 483,914 pages |
| One grant, 1% of the files | 87 ms, 3,641 pages | 113 ms, 6,317 pages | 147 ms, 7,084 pages |
| 1,000 grants, 100,000 chunks | 878 ms, 90,540 pages | 1.5 s, 97,336 pages | 1.4 s, 114,799 pages |
| 10,000 grants, 1,000,000 chunks | 3.3 s, 445,650 pages | 4.9 s, 478,536 pages | 4.4 s, 555,537 pages |

**More words.** At 10,000,000 chunks, 3, 5, 10 and 20 common words take 0.4, 0.6, 1.1 and 3.3 seconds at `k` = 1,000. EXECUTED. Ten common words at 100,000,000 chunks would take about 11 seconds. INFERRED, ten times the ranges

**Several at once.** One, two and four searches of three common words at once took 4.9, 4.2 and 4.3 seconds each on four cores. They do not wait on each other, and each one uses a core. EXECUTED

**Empty caches.** The same search took 6.7 seconds with nothing cached and 4.1 with everything cached, after a night's changes. It read 490 MB from disk. A rare word took 168 milliseconds against 21. EXECUTED, on this machine's disk

**What a day of this costs.** 15,000 searches a day at two a second would keep about eight cores busy at peak if every search were three common words at `k` = 1,000, and between 0.1 and 1.3 cores if every search held one common word at `k` = 10, just rebuilt and after a night. INFERRED. The true mix of words is not known.

## The other shapes

**One row a posting.** The engine groups and sums 29,833,798 rows. It writes 2,927 MB of temporary files and takes 31.2 seconds at 100,000,000 chunks on Postgres 19. EXECUTED. A row costs 44.5 bytes, of which 28 are the row's own header and pointer and 12 are data, and 76 bytes with its index. That confirms that most of the earlier study's 40 bytes was header. On SQLite the same shape takes 1.5 seconds at 10,000,000 chunks and stays in 40 MB, so about 15 seconds at 100,000,000. The last figure is INFERRED.

**Arrays, one statement.** Row headers go away (9.7 bytes a posting), but every posting still becomes a row inside the statement. The time and the temporary bytes are the rows shape's: 309 MB and 3.4 to 3.7 seconds at 10,000,000 chunks. EXECUTED. The plan also changes after `ANALYZE`, from an index scan to a sequential scan.

**Arrays in steps.** Taking 160,000 numbers at a time holds memory at 11.6 MB with no temporary files. This is what makes a server-side shape bounded. It still makes a row of each posting: 1.8 seconds at 10,000,000 chunks, four to five times the ranges shape. EXECUTED

**Today's blocks decoded in PL/pgSQL.** One posting costs 1.3 microseconds, so three common words would take about 40 seconds. EXECUTED for the unit, INFERRED for the total

**The engines' own text indexes.** GIN and FTS5 find chunks but do not skip any. For three common words they visit 89% of a real corpus of 31,991 chunks. FTS5's own ranking gives none of the right ten, because it sets the weight of a word found in more than half of the chunks to almost nothing. Neither can count over what one caller reads. EXECUTED

**Third-party extensions.** None was run. All of them count over the whole index, and requirement 5 forbids that. READ

- pg_textsearch: PostgreSQL licence, Postgres 17 to 19 only, must be loaded when the server starts. Its own documentation says its statistics include rows that row security hides. Search results place it on [Tiger Cloud](https://www.tigerdata.com/docs/deploy/tiger-cloud/tiger-cloud-extensions/pg-textsearch) and on [AlloyDB and Cloud SQL](https://www.tigerdata.com/newsroom/google-cloud-brings-native-bm25-full-text-search-to-alloydb-and-cloud-sql-via-tiger-datas-pg_textsearch).
- ParadeDB `pg_search`: AGPL-3.0, must be loaded at start. [Neon no longer takes new installs](https://neon.com/docs/extensions/migrate-pg-search-to-lakebase-text), and ParadeDB's own route to a managed service is [a replica](https://docs.paradedb.com/deploy/replication).
- VectorChord-bm25: AGPLv3 or ELv2.

**An extension of vfs's own.** Not built. The SQLite kernel shows what compiled code would gain, because it is the same work without PL/pgSQL: 1.5 seconds against 3.8 for three common words at 100,000,000 chunks. EXECUTED for both. Amazon RDS lets a customer add extensions [only in trusted languages](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL_trusted_language_extension.html) such as PL/pgSQL, and compiled code is not among them. Other managed services are taken to be the same. INFERRED

**A split between server and host.** The recommended shape is already this split, with the merge inside the function. Moving the merge to the host would add a statement a range and save nothing.

## What it costs to store and to build

EXECUTED on Postgres 19 with the real corpus, 9,053,495 postings, in logged tables. `probes/09-what-the-index-costs`

| | Today | Ranges |
|---|---|---|
| Postings | 96.8 MB | 143.0 MB |
| Word summaries | 54.0 MB | none |
| Chunks, lengths and files | 11.4 MB | 4.0 MB |
| Bytes a posting, all told | 17.9 | 16.2 |
| Log written | 232 MB | 178 MB |

At this size the two are equal. At 100,000,000 chunks they are not, because today's blocks fill up and their fixed cost disappears: about 5.3 bytes a posting against about 9. That is about 90 GB against about 65 GB. INFERRED

Four partial passes added 786,720 postings: 20.8 MB in the new shape against 31.9 MB in today's. EXECUTED

The builder numbered and wrote 9,053,495 postings in 3.5 seconds on one core. EXECUTED

The record of dead numbers held 4.7 MB after a day and 86.6 MB after a night. EXECUTED

**Chunk numbering.** The design needs numbers in path order. A caller's folder is then one interval, and the statistics of what the caller reads cost two seeks a path range. It gains nothing for a caller who reads everything: a corpus whose words cluster by folder still visited every range. EXECUTED

## What it would cost to build

- The new tables on Postgres, and the bounds and range rows on SQLite. The builder in `crates/vfs-core` writes both, numbered in path order.
- Partial passes that write a segment of their own and mark the numbers they replace as dead. One record of the dead serves every word.
- The SQL function, created with the schema and versioned with it.
- The SQLite kernel, in the crate. The probe runs it as a process of its own. How it reaches vfs's own connection was not tried.
- The Rust scorer stays as the referee in tests, changed to the whole-number weights.
- `search` changed to send path ranges and read `k` rows. Files written since the last pass are still scored in the host from their fresh rows, as today. The returned rows are still judged again against the caller's rights, as today.

## What this work did not cover

- **Files a caller owns outside any granted folder, and files open to everyone.** They would enter as more intervals, one a file. Single files as grants were measured on the real corpus at 4,000, and folders at 10,000. An owner of 100,000 scattered files was not measured.
- **A folder that is moved.** Its files must be posted again, or a record of moves kept.
- **Changes between passes.** A file deleted or moved since the last pass still counts in the statistics of a caller who could read it at its old path, until the pass marks it dead.
- **The managed services.** Their own pages could not be opened from this environment. The statements about them come from search results. Amazon RDS lists pgvector 0.8.2 for Postgres 19 ([list](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html)). Azure's release notes list [0.8.0](https://learn.microsoft.com/en-au/azure/postgresql/flexible-server/release-notes). Cloud SQL's version and Supabase were not confirmed.
- **The mix of words that real searches hold.** It decides the average cost, and no log was available.
- **A real vocabulary at 100,000,000 chunks.** Bytes at that size are INFERRED.

## Choices left for a ruling

1. **How many chunks a search asks for.** Today's 1,000 keeps fusion deep and costs 2.0 seconds for a rare word with two common ones. Ten costs 0.07 seconds for the same words. A figure between them was not measured, and what fusion loses by it is a ranking question.
2. **Whether a very common word is searched at all.** Leaving out words found in most chunks bounds the worst search. It also changes answers, and today every word counts.
3. **Exact counts of the dead, or counts corrected at the rebuild.** Exact counts meet the ruling on visible statistics and add 0.6 seconds after a day's changes for a caller who reads everything. Correcting them once a day is cheaper, and the statistics are then up to a day out of date.
4. **pgvector as an engine for arithmetic.** It is already required and present. But the ranking would then depend on operators meant for embeddings, across every version vfs supports.
5. **A compiled extension for servers that allow one.** It would be about 2.5 times faster and would be a second engine to keep equal to the first.
6. **The size of the index.** About 40% more bytes at the reference scale buys the arithmetic. Keeping today's blocks as well, for a referee, would cost both.
7. **The pivot length of 256.** Bounds are stored for chunks of an average of 256 words. An average far from it leaves the answer right and makes pruning weaker. It could be fixed, or set at each rebuild.

## In one line

Postgres can rank by words itself with what vfs already installs, in 27 MB and one statement, and a search made only of common words is the one that stays slow.
