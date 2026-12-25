# Evaluation of pull request 140, "Path-ordered chunk ordinals for O(spans * log N) search": the numbering is right, the change as it stands should not merge

Written on 2026-12-25 against the tip `b5f0b8e3` and `dev` at `0b0dbfda` (after pull request 151). Each claim is marked EXECUTED (run for this evaluation), RECORDED (a figure in the branch's own result files or reviews, not rerun), READ or INFERRED. `S/` stands for `src/vfs/storage/backends/database/`; `W/` for `agents/2026-12-16-google-drive-scale-performance/`. The probes are beside this file in `probes/`.

## Verdict

Do not merge as it is. Keep the direction, chunk numbers in path order, and bring it to `dev` again as a smaller change after two decisions: which statistics a partial caller is scored under, and how a stale number is recorded. The reasons, ranked:

1. It lets a partial caller read the exact number of hidden files that hold a word, and the ruling that allowed whole-corpus statistics says it does not.
2. A search costs about 15 PostgreSQL blocks for each file changed inside the caller's regions since the last rebuild, on the branch's own figures. No remedy is built.
3. It does not merge: 17 files conflict, and one collision is silent. Both sides call different table layouts schema 45, so a store of one build is accepted by the other and then fails.
4. Its description is out of date and overstates the gain. Most of the 15 to 34 times is already on `dev`.

## What it is

**The problem.** A partial caller may read some files. On `dev`, its lexical search counts every chunk the caller may read, reads every posting block of every query term, and resolves the rights of every chunk those blocks name (READ, `visible_lexicon`, `_visible_corpus`, `_all_blocks`, `_visible_chunks` in `S/lexical.py` on `dev`, whose docstring says so).

**The mechanism on the tip**, READ in `S/lexical.py`:

- A full rebuild numbers every chunk in the order of its file's path. A folder is then one run of numbers.
- `vfs_lex_entry_ranges` holds each file's first and last number. The caller's grants become number intervals ("the reach") by index seeks, merged in the engine.
- The Rust scorer skips posting blocks outside the intervals.
- `vfs_lex_drift` holds a row for each path where the base numbers are stale: moved, trashed, or indexed again by a partial pass. A search cuts those numbers and adds the new ones.
- Every caller is scored under the statistics of the whole index. `lexical_stats` is withheld from every caller but the system, and the named terms are limited to those a returned row holds.
- Candidate rows carry fewer columns; the rest are read for the winners only.

**Formats.** New tables `vfs_lex_entry_ranges` and `vfs_lex_drift`; new column `vfs_lex_docs.lex_ordinal`; new indexes `ix_vfs_lex_docs_ord`, `ix_vfs_lex_entry_ranges_entry` and `ix_vfs_lex_df_term`; index format 5. The branch declares schema 45 and protocol 26. A rebuild also runs `VACUUM (TRUNCATE false)` on the range table on PostgreSQL.

**The description no longer matches.** READ: it promises statistics over the visible set, prefix sums, an exact vector path and tuned HNSW scan settings, at schema 44. The spec records the first three as removed on 2026-12-18 and 2026-12-19 (`W/specs/path-ordered-chunk-ordinals-for-search.md`, the two "Changed by" sections), and no setting of `ef_search` or `max_scan_tuples` is in `src/` at the tip.

## What a merge would carry

EXECUTED with `git merge-tree` in a scratch clone, `dev` at `0b0dbfda`:

| Part | Size |
|---|---|
| The whole difference against `dev`, conflict markers included | 137 files, 11,970 lines added, 723 removed |
| `src` and `crates` | 24 files, 1,965 added, 442 removed; `S/lexical.py` is most of it |
| `tests` | 26 files, 2,418 added, 196 removed |
| `agents/` | 84 files, 7,580 added: result files, reviews, repro scripts, specs |

- **Pull requests 138 and 139 are already on `dev`.** Pull request 148 carried both (READ, its description). EXECUTED: 139's merge commit differs from 148's squash in `src`, `crates` and `tests` by one file, 167 lines that `dev` has and it lacks. The trial merge shows no traversal or group-closure change. Nothing of 138 or 139 depends on 140.
- **The tool stack** (142, 147) is on `dev` as well. The 911 commits and 675 files GitHub shows are mostly that work.
- **It deletes no file of `dev`.** Of what it changes for a caller, the largest item is in no title: the statistics rule.

## The problem is real

- **`dev`'s cost follows the corpus the caller can read, not the answer.** EXECUTED on SQLite, one warm search for a word one file holds, everyone reads the store: 48,100, 174,000 and 342,100 engine steps at about 2,000, 8,000 and 16,000 files. The branch takes 8,100, 26,100 and 50,100.
- For a word every file holds, `dev` grows with the hidden files too: 60,300 and 341,400 steps for a caller of 200 files beside 2,000 and 16,000 hidden ones. The branch takes 18,000 and 61,100.
- INFERRED at the reference deployment: a caller who reads most of the store makes `dev` aggregate up to 100,000,000 chunk rows a search. A term in 1% of the chunks names 1,000,000 chunks, each resolved by statements of about 32,000 keys. That fails the rule that a read costs what it returns.
- **The workload.** The benchmark's callers hold 50 to 1,000 grants, and the ladder 1 to 10,000. `AGENTS.md` marks the number of groups and the share of files under grants as an assumption, so no source says how many callers are partial or how wide they are. The narrow caller, where this change gains most, is not shown to be the common one. READ in the branch's own draft: in a store with no posture set, every named caller takes the partial road.

## The design, mechanism by mechanism

**Path-ordered numbers: right.** The repository's own research proposed them on 2026-09-28 (`context/research/2026-09-28-search-statistics-under-permissions-precedent.md`, option e) and 2026-09-30 (`context/research/2026-09-30-search-document-level-security-prior-art.md`, candidate B). RECORDED on PostgreSQL 16, blocks a warm lexical search reads, base `fced7269` against the last measured head:

| Grants | Base | Head |
|---|---|---|
| 1 | 4,552 | 349 |
| 1,000 | 8,638 | 6,387 |
| 10,000 | 71,942 | 60,843 |

The gain is 13 times for one grant and 1.2 to 1.4 times for many. On SQLite 10,000 grants cost 1.39 times the base (872,500 to 1,210,100 steps).

**Stale numbers (`vfs_lex_drift`): the weak part.**

- EXECUTED on SQLite, 16,000 readable files, a word one file holds. The branch costs about 200 steps a stale file; `dev` does not grow that way.

| Files overwritten and posted | Branch | `dev` |
|---|---|---|
| 0 | 50,100 | 342,100 |
| 4,000 | 890,100 | 537,700 |
| 16,000 | 3,282,100 | 537,700 |

- The branch is dearer than `dev` from roughly one file in ten changed (INFERRED from the table).
- RECORDED on PostgreSQL 16: after 10,000 overwrites and a pass, 149,507 blocks against the base's 40,845; after 10,000 renames, 124,731 against 4,994.
- INFERRED by linear extension, a caller who reads the whole store: the evening's 50,000 changed files are about 750,000 blocks a search. The nightly million is about 15,000,000 until the rebuild folds it. Just after a rebuild the same search reads hundreds. `dev` is also expensive for such a caller, so in working hours the branch is no worse than comparable; after the batch it is much worse.
- READ: a folder rename writes two rows a file, so 100,000 files write 200,000 rows.
- The branch's draft offers three choices and none is ruled: `agents/2026-12-19-a-directory-move-or-trash-is-one-stale-row-for-its-whole-subtree/spec.md`.

**Statistics of the whole index: the ruling rests on a wrong premise.**

- The ruling of 2026-12-18 accepts "a graded estimate" and says the caller does not learn "the exact count" (`agents/2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md`, "The ruling"). It is to be revisited if a reason to disagree is found.
- EXECUTED (`probes/leak.py`): a caller who may write in one folder plants seven small files and sends two searches. From the scores alone it recovers the exact size of the index, and the exact number of hidden files that hold the word "layoff": 0, 1, 7 and 40, right each time. On `dev` the same attack returns 0 every time.
- READ: `context/research/2026-09-05-glean-statistics-leak.md` measured the same on 2026-09-05: 99 to 100% exact from scores, 98.8% from the order alone. It also found that coarser counts do not help, and that visible-set statistics cost no measurable ranking quality. `context/standards/roadmap.md`, item E5, asks for a test that asserts the opposite of what this change does. The branch's spec cites none of these.
- READ: the tutorial `documentation/tutorials/control-who-can-access-files.md` tells users that a file a person cannot see does not exist for them. The change does not amend it.
- Ranking changes for every partial caller. EXECUTED, 60 three-word queries over 3,000 files: a partial caller's top ten held the same files in 42 and the same order in 14. The system caller's rows and scores were identical in 59 of 60; the one difference was not examined.
- What speaks for whole-index statistics: scores are comparable between callers, nothing is counted per caller, and Elasticsearch does the same and documents it. That is a fair choice if it is made knowingly and written for users.
- For a system whose promise is governed access, statistics over the visible set are the better rule. The numbering makes them cheap at few grants: the study of 2026-09-28 measured 3.3 KB of blocks a query with one hidden range. The branch gave them up because it kept them exact against the day's writes. INFERRED: they need no such exactness. Counted over the caller's intervals of the base alone, they are a function of files that lay in the caller's folders at the last rebuild. The edge left is a caller granted a folder after a file left it the same day.

**The index `ix_vfs_lex_df_term`: should not land.** RECORDED: the full rebuild rises from 4,756,137 to 6,881,648 blocks (1.45 times), of which this index is 1.29, and a pass over 2 large files from 2,441,439 to 4,322,285. The branch's final review finds it costs more on the index path than it saves on searches.

**Late materialization: sound and separable.** It saves bytes and adds no statement. It must be written again over pull request 150's answer.

**The vector leg is unchanged.** The exact path was removed, so a hybrid search by a caller of many grants still pays the old fan of statements. RECORDED, PostgreSQL blocks, 1,000 shares, hybrid: 29,192 at `08047ac4` and 24,772 at the last measured head.

**Locks and transactions.** READ: reads take no lock. The seal is the last statement of its transaction, one statement over all unsealed rows; its length after a million rows was never measured. The publish relabels rows by an update on a table whose key does not lead with the epoch, so it scans the table. A race is known and not fixed: on PostgreSQL a file moved back to an earlier path while a rebuild starts can be missing from a partial caller's search until the next rebuild (`agents/2026-12-23-a-topology-write-keeps-its-stale-record-through-the-seal/spec.md`). It hides a file and leaks nothing.

**Statement size.** READ: spans travel as one array or JSON value, and on PostgreSQL above eight pieces the statement reads the grants itself, so no statement passes a bind cap. Rows received still follow the caller's own scattered files: 102,585 rows at 100,000 owned files (RECORDED).

**SQLite.** EXECUTED, not in the branch's records: where the planner's statistics show one owner for the whole store, the own-files statement scans `vfs_entries` whole, about 3 steps a file on every partial search, at rest (`probes/per.py`). A store filled by one loader is the ordinary demo.

## Beside `dev` today

**Pull request 149 (`vfs_fresh`).** Two mechanisms for two parts of one timeline, not duplicates.

- A fresh row lives from a write until the partial pass that indexes the file, then is deleted (READ, `reclaim_encoded` in `S/fresh.py`). A stale row for an overwrite starts at that same moment and lives until the full rebuild. Stale rows therefore cannot be derived from fresh rows as they are.
- They compose: the overlay ranks pending files and the reach covers indexed ones. A merge must decide which statistics score the overlay; on `dev` they are the caller's.
- The overlap is in the job, "this file's old numbers are dead". One record of dead numbers could serve both.

**Pull request 150 (every ranked chunk).** The branch keeps only the best few chunks an entry (`TOP_CHUNKS`), hydrates from the first, and takes the terms it may name from the rows sent. All three are rewritten over `dev`'s `_answered` and `_Piece`. This is most of the conflict in `search.py`: 7 hunks, 130 lines.

**Pull request 151 (grammar workers).** `CHUNK_GENERATION` 3 makes the next rebuild split every file again, about four hours at ten million files by `dev`'s own guide. The slices end differently, so where the seal runs is decided again. READ: the two places the branch seals from are both conflict hunks.

**Versions.** `SCHEMA_FORMAT_VERSION = 45` merges with no conflict, and the version check compares that number alone. EXECUTED (`probes/cross.py`): the branch opens a `dev` store without complaint, reads and writes, then fails every search, delete and rebuild on a missing column or table. The other way round, `dev` fails every write and rebuild. The merged tree must be schema 46, protocol 29, index format 5.

**Size of a correct merge.** 17 conflicted files hold about 320 lines between markers. Joining the text is mechanical. The four decisions are not: statistics, stale records, the overlay's scoring, and the seal's place. `search.py` needs no redesign; the stale-record half of `lexical.py` does.

## The evidence

- **CI** was green on the tip, 16 of 16, PostgreSQL 15 to 19 included (READ through the API), against the base of that time.
- **The headline speedups** compare with `dev` before pull request 137. READ in the spec's own "Builds on": 137 alone made the 1,000-share hybrid search 13.5 and 15.2 times faster. The spec and the description together give what is left for 140 at that commit: 153.8 to 136.2 ms on SQLite and 187.0 to 120.9 ms on PostgreSQL. The code has been rebuilt since, and in the last recorded run the 1,000-share hybrid took 424 ms against 418 at `08047ac4`, on a clock that varied between runs.
- **"18/18 PASS"** is a gate against that old baseline. The strict gate against the real base fails on both engines (READ, final review, "Strict gate").
- **Corpus.** The scale `small`: 40,500 entries with the added shapes, about 250 times fewer than the reference deployment's files. The benefit for a narrow caller should hold with size, since seeks grow with the logarithm; the ratio for many grants should not be read as a law.
- **Blind spot.** A search after writes was added on 2026-12-18, but the files written lie outside every measured caller's folders. No row shows the cost of stale files inside them.
- Calls are serial. Contention is not measured by the benchmark.
- **Tests are strong on correctness.** READ: an oracle test compares a partial caller's answer with the system's across moves, trash, restore, purge, replace, overwrite and grants, with and without a partial pass; crowding, plan shapes and the delta count are pinned on both engines. RECORDED: random differential runs found no leaked row.
- **Reviews' findings standing on the tip:** the cost a stale row (major), the term index (major), the seal race, files emptied keep their old numbers (also on `dev`), the system caller's search at 5,441 to 7,263 blocks, 100,000 rows for an owner of 100,000 scattered files, and no `ANALYZE` after a rebuild (29 times the blocks until statistics exist).

## Prior art

- **Elasticsearch** scores under document-level security with statistics of the whole index, and documents that a user can count the inaccessible documents holding a term: [security limitations](https://www.elastic.co/docs/deploy-manage/security/limitations). Read through a search summary; the site was not reachable.
- **Büttcher and Clarke, FAST 2005** show the attack and answer it with statistics over the readable files: [the paper](https://www.usenix.org/legacy/events/fast05/tech/full_papers/buettcher/buettcher_html/index.html). [A 2017 IEEE S&P paper](https://www.cs.princeton.edu/~lw19/pub/sp2017.pdf) shows it on shared hosted indexes. Both read through search summaries.
- **Lucene** reorders document numbers to shrink postings and notes faster queries: [BPIndexReorderer](https://lucene.apache.org/core/9_9_2/misc/org/apache/lucene/misc/index/BPIndexReorderer.html). It records deleted documents as one bit set a segment, for every caller alike (READ in the repository's study of 2026-12-17).
- **Glean** says permissions are enforced at query time and publishes nothing found on ranking statistics: [its documentation](https://developers.glean.com/libraries/indexing-sdk/permissions). No public writing by Google Drive on this was found.
- **PostgreSQL** row security keeps full-text operators from using an index, since they are not leakproof: [mailing list](https://www.postgresql.org/message-id/20190813213930.GO16436@tamriel.snowman.net). Its ranking function uses no corpus statistics (READ in the study of 2026-09-28).
- **Vespa** was not read here; the study of 2026-09-28 records statistics over all documents of a node.

## Alternatives

| Form | Judgment |
|---|---|
| Whole-index statistics, judge hits after, fetch more | Simplest, and `dev` already does it for the system caller. A narrow caller's rows are crowded out: the branch rejected it for that on 2026-12-19. It leaks as above |
| Rights written into the postings | A grant on a folder would rewrite every posting beneath it. Rejected |
| A bitmap for each caller or group | About 12 MB a principal set at 100,000,000 chunks, rebuilt on each change. Hold in reserve |
| Path ranges without numbers | Still joins every posting to its entry. Does not remove `dev`'s main cost |
| **Numbers in path order, with one shared record of dead numbers** | Recommended, INFERRED, needs a short experiment |

**The recommended form.** A base number that is stale because its file was overwritten or trashed is dead for every caller. Record that once, by number, in blocks the scorer reads beside the posting blocks it already fetches, as Lucene does. A search then pays for the blocks it scores and not for every changed file in its folders. The system caller gains too: today it has no protection, and strong overwritten files can empty its answer. EXECUTED on `dev`: 0 rows where 10 were due, once all 16,000 matching files had been overwritten and posted. A file moved in still needs a record by path, one row for a folder.

**What to land:**

- *Nearly as it is:* the numbering, the range table, the Rust interval pruning, the path-ordered rebuild read, the oracle and crowding tests, the benchmark's new fronts.
- *After change:* the statistics; the stale record; late materialization over pull request 150; the own-files statement on SQLite; one benchmark front whose writes lie inside the caller's folders.
- *Not at all:* `ix_vfs_lex_df_term`; the withheld `lexical_stats` and terms, if visible-set statistics return; the raw result files, whose figures are already in the specs.

## Decisions for the developer

1. **Which statistics score a partial caller?** Recommended: the visible set, counted over the base numbers alone, with an experiment first at 1, 1,000 and 10,000 grants. For very many scattered grants, where counting edge blocks is dear, use statistics of the files everyone may read. If whole-index statistics stay, the ruling is restated as "an exact count can be recovered", and the tutorial and roadmap item E5 change with it.
2. **How is a stale number recorded?** Recommended: one shared record of dead numbers, and one row for a moved folder. Accepting the cost is workable only if the rebuild always follows the nightly batch, and searches in between would still pay it.
3. **Merge this branch or cut a new one?** Recommended: a new branch from `dev`, taking the parts named above, then close 140 with a link. If 140 is kept, merge `dev` into it, set schema 46 and protocol 29, and rewrite the description.
4. **Is the term index dropped?** Recommended: yes.
5. **How wide are the callers?** Recommended: state in `AGENTS.md` the caller this is designed for, for example a store where most files are readable by all and a few folders are not.

## Not checked

- PostgreSQL: nothing was run. Its figures are the branch's own.
- The merged tree was not resolved, built or tested.
- The recommended forms are designs, not measured.
- The seal's length, contention and memory at scale.
- A finding on `dev` left unexplained: with 8,000 hidden files in `probes/p.py`, a search for a common word took 340,695,700 steps for a partial caller and 41,212,300 for the system, three runs of three, and normal figures at 2,000 and 16,000. A second script at 8,000 did not show it. The branch did not show it.
