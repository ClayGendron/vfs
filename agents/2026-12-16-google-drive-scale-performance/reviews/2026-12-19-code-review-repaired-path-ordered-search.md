# Code review of the path-ordered search, merged onto its base and repaired under the whole-corpus ruling: it does not land yet

Written on 2026-12-19. It covers `perf/arch-3-path-ordered-search` at `bf4e125a` against its base `fced7269`, the change as a whole: the change first reviewed at `6f672981`, the merge of its rebuilt base at `6416a3fe` (schema 43), the benchmark front that searches after writes at `14d0ee9d`, the ruling at `47f3ce97`, and the repair `ac3e6f24..bf4e125a`. One independent lens on a quiet machine was given the diff and the specs, never the summary written with the change. Each finding below was executed on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1 unless it says READING. The scripts are under [repro/rev140b](repro/rev140b); they name the scratch paths of the machine they ran on.

## Verdict

- **Security.** No hidden row was returned in any probe on either engine, and `lexical_stats` reaches only the system caller. Two things reveal more than the ruling stated: the answer's list of query terms names a term only hidden files hold (major 1), and a score gives a graded estimate of how many hidden files hold a term (major 3).
- **Correctness.** A narrow caller's search can return nothing after a large directory moves out of its folder (critical 1).
- **Scale.** A search no longer follows overwrites or moves elsewhere: the 1-grant lexical search read 284, 290 and 312 blocks at rest, after 1,000 overwrites and after 1,000 moves, where the merge head read 646, 1,931 and 7,083. It still follows moves out of and inside its own spans (major 2), and a caller of many grants pays more than on the base (minor 1).
- **Design.** The stale-number record is written at one place and the rebuild streams path order; the exact vector path does not earn its place (major 4).

It does not land yet.

## Critical

1. **Files moved out of a caller's folder can crowd out every visible hit until a rebuild that builds.** EXECUTED, `crowd.py <sqlite|pg> moved 4500`. A caller granted `/team`, which holds 12 weak visible matches and 4,500 strong matches under `/team/h`; a full rebuild; then `/team/h` moved to `/secret/h`. On the head, both engines: 0 rows, `legs.lexical.hits` 0, and a `truncated` record `{'window': 16000, 'found': 0}`; the same after a partial pass. On the base: 10 rows, no truncation. A rebuild with nothing dirty publishes nothing and leaves the numbers stale, so on a quiet store the loss lasts. A move is recorded only under its new path; the moved files' base numbers stay inside the span's interval, and the probe stops at 1,000 and then 4,000 chunks. At 10 chunks a file about 400 matching files moved out of a shared folder are enough. The truncation record also tells the caller that hidden matches lie in its range. The trashed form (`crowd.py sqlite trashed 4500`) fails on the base too and is older than the change. No test holds more hidden numbers in a reach than the probe window; the property test uses 9 files. Direction: record a moved, trashed or purged file under its old path as well, and cut its numbers out of the reach.

## Major

1. **`legs["lexical"]["terms"]` names a query term that only a hidden file holds.** EXECUTED, `termsleak.py pg`: on the head `common zanzibar` gives `['common', 'zanzibar']` and `common qwertyuiop` gives `['common']`; the base gives `['common']` for both. It needs no write and no visible file holding the term. Ruled on 2026-12-19: list a term only if it matched a row returned to the caller; the system caller keeps every term.
2. **A search's cost follows the day's moves inside and out of its own spans.** EXECUTED. Moved out (`movecost.py sqlite`): after 1,000 or 2,000 files move out of `/team` and a partial pass, the caller's search resolves and judges 1,000 and then 2,012 ranked chunk rows, where the base resolves 1,000 and then 12. Renamed inside (`renamecost.py pg`): after a rename of 0, 1,000 or 10,000 files inside the caller's own folder, every search receives 1, 1,001 or 10,001 reach rows until the rebuild. At the reference deployment a rename of a folder of 100,000 files costs about 100,000 rows a search for every caller of that folder all day. The benchmark's moves lie in folders no ladder caller sees, so it cannot see this. The moved rows can be summed a folder at a time in the engine, as the owner rows are.
3. **What a score reveals is more than the ruling's text said.** EXECUTED, `scoreleak.py sqlite`, query `zanzibar common`: the relative score of a visible file read 0.172, 0.194, 0.212 and 0.315 with 0, 1, 2 and 10 hidden files holding `zanzibar`, and the order flipped at 100; the base read 0.001723 in every case. A caller who can read one file holding a term learns a graded estimate of how many hidden files hold it, from one query, with no write. That is the nature of whole-corpus BM25, not a defect. The ruling was re-confirmed on 2026-12-19 on this premise, and the spec's text is corrected.
4. **The exact vector path does not earn its place.** READING, `search.py:865` to `892`, and the spec `agents/2026-12-18-the-exact-vector-path-serves-a-partial-caller-on-a-working-day/`. It runs only with an empty overlay and one live epoch, a few minutes a day, and no benchmark search takes it. It costs about 180 lines, a `DialectProfile` field set to 4,000 on both engines, and tests that patch `storage._host._profile`. Ruled on 2026-12-19: removed from this change.

## Minor

1. **A caller of many grants pays more than on the base.** EXECUTED by the benchmark, which reproduced the change's own counts. PostgreSQL lexical blocks, base to head: 1,000 grants 8,638 to 11,368; 10,000 grants 71,942 to 110,672; bytes received at 10,000 grants 150,159 to 695,452, and ramp round trips 2 to 5; `aftersearch_0_lexical_g01000` 8,748 to 17,290. One grant: 4,552 to 333. READING, `lexical.py` `visible_reach`: the reach costs index seeks and a row returned for each span, and the skipping it buys follows how clustered the caller's files are; the ladder's grants are single files spread through the corpus, which skip almost nothing.
2. **The read of sealed moved rows during a rebuild is pinned by no test.** EXECUTED: the mutant `drift.c.epoch.in_([0])` passed the 3,040 tests of the seven search, index, refresh and trash files; `midrebuild.py pg` shows the head finds a moved-in file during a rebuild and the mutant returns nothing.
3. **The system caller's lexical search reads about 1.7 to 2 times the blocks.** EXECUTED, `syscost.py` and `EXPLAIN`: `search_hybrid_unscoped_system` 5,441 to 7,248 blocks; the hit-resolution statement reads 3,409 against 1,735, a parallel index-only scan of all of `ix_vfs_lex_docs_ord` for the epoch with no Memoize, where the base scanned `vfs_lex_docs`. Both read the whole epoch on the small snapshot, which is older than the change.
4. **The rebuild reads chunks in path order by one index seek per entry.** EXECUTED, `pageplan.py`: the plans on PostgreSQL 18.7 and 19.0 are bounded before and after `ANALYZE`, an index scan of `uq_vfs_entries_path_generation` and of `uq_vfs_chunks_entry_index`, 2,800 to 5,000 buffers per 1,024 entries. Statements 121 to 152 on PostgreSQL and 547 to 585 on SQLite; lexical bytes written an epoch about 7% more. At 100,000,000 chunks the chunk heap is read in random order where the base read it in sequence; that I/O was not measured.
5. **The two SQLite plan tests of the rebuild's page fail on Python 3.14.** EXECUTED by the pull request's `test (3.14)` leg: `test_the_chunk_page_plan_is_the_engines_own` and `test_the_chunk_pages_build_no_filter_per_page` allow no sort or a sort of the last term of the order, and the SQLite of that interpreter plans the page as a co-routine and sorts its rows in a temporary B-tree, one page's rows and not a table.

## Nit

- `exact_vector_threshold` is the same value on both engines, and tests mutate private host state; both leave with major 4.

## The strict gate

Both engines fail the strict gate against the base files; every `aftersearch` shape check passes on both. Caused by the ruling: all 50 `fingerprint` lines an engine, on searches by partial callers, whose fingerprints are now the same at every rung. Caused by the change's cost: the ladder's bytes, largest flight and ramp at 1,000 and 10,000 grants, `aftersearch_*_g01000` bytes (5.1 times), the shape checks lexical 1,000 over 100 (7.91), 100 over 10 (3.24) and vector 1,000 over 100 (3.97) on PostgreSQL and lexical 10,000 over 1,000 (9.28), 1,000 over 100 (5.83) and vector 1,000 over 100 (2.51) on SQLite, one more statement on every partial search, the full rebuild's statements and round trips, and one more on a refresh (READING: the delta's range rows). The machine or the snapshot: the lines marked `different snapshot` and the one to three round trips of `control_refresh_4` and `hostile_refresh_2`. The outputs are `repro/rev140b/compare_{postgres,sqlite}.txt`. No entry was accepted.

## The first review's findings

1. The stale table read whole: overwrites and moves elsewhere resolved; moves out of and inside a span open (critical 1, major 2).
2. Rebuild memory and membership statements: resolved; random reads at scale open (minor 4).
3. The restore write unpinned: resolved; one write site, `move_postings`, and the mutant without it fails 14 tests.
4. Owner rows: resolved, READING.
5. The unsealed rows of an overwrite: resolved; nothing is recorded.
6. The fast paths: written as a spec; ruled removed (major 4).
7. Bytes that grow with grants: written as a spec, and confirmed (minor 1).
8. The vector count and a fresh store: written as a spec.

## Clean

No hidden row returned in any probe on either engine. `lexical_stats` absent for a partial caller and present for the system. Mutants killed: no move record, no seal, no reach arms beside the spans, no delta arms, no relabel at publish, statistics always sent (5 failures), the merge never sent statistics (2 failures). The seal and the relabel are right during a rebuild on PostgreSQL. A rebuild with several trashed generations at one path succeeds. The move record is chunked by the membership budget divided by 3, READING. No test reads a clock or is skipped by hand.

## Not checked

PostgreSQL 15 and 17. The file system, MCP and sync faces on PostgreSQL. A crowding case of owned folders. How long a writer waits behind the seal. A move racing a rebuild under load. Random reads of the rebuild at scale.

## One line

The repair makes a search follow its spans and not the day's writes elsewhere, and keeps every hidden row out; it waits on old paths recorded for files that leave a span, matched terms only in the answer, the exact vector path removed, and a ruling on what a caller of many grants may cost.
