# tests/storage/database, start of the alphabet through test_reads.py: which tests earn their place

## Summary

- Tests collected in the area: 1,443, in 42 files; a 43rd, `test_cli_postgres.py`, collects none without a server. The 43 files hold 31,097 lines.
- Reading depth: the body of every test in the 43 files was read, the Postgres-only tests and the server legs included. Of the tests cited from outside the area, those in `test_trash.py` and `test_topology.py:297` were located by name, not read through. Nothing was run: no test, no mutant, no coverage.
- The first table counts the ids collected without a server. The Postgres ids are counted apart, in the section on the server legs.
- Paths below are relative to `tests/storage/database/` unless they start with another root. "src" means `src/vfs/storage/backends/database/`. A claim is READ unless marked INFERRED.
- Seconds are the wall seconds of the timing study under `agents/2026-12-25-a-pull-requests-tests-finish-in-five-minutes/spikes/01/results/`; it names only the slowest tests, so most rows have none.

| Verdict | Collected ids | Known seconds |
|---|---|---|
| Remove | 10 | not measured |
| Merge (ids that go) | 54 | 15.7 |
| Thin the parameters (ids that go) | 54 | 9.3 |
| Keep, cheaper | 20 | 78.4 now; most of it recoverable (INFERRED) |
| Unsure | 4 | inside the other 32 s of `test_grants_read.py` |
| Keep | 1,301 | the rest |
| Postgres ids that can go, a server version | 90 of 364 | not measured |

- The findings that matter most:
  - On the server legs, 90 of the area's 364 ids can go, 61 of them with high confidence, and each is run by five jobs: 450 of 1,820 runs. The largest groups send the same SQL as SQLite and assert Python logic, or vary a parameter that changes nothing.
  - The five asyncpg jobs run the same tests on five server versions. In this area only a few tests can turn on a version: the ones that read a plan. One full version on a pull request, and the others on `dev`, `main` or a schedule, would save more than every verdict here together (INFERRED); whether the other areas hold tests that turn on a version is for their reports.
  - `test_fresh.py:800` spends 42.3 s, the largest single cost in the area, on 600 greps over 3,000 files; the law it checks is about a pattern and a body, not about the size of a store.
  - `test_judgement_answers.py:256` and `:264` build and run the same 80 cases twice, once to compare answers and once to compare statements: 15.7 s for a second identical run.
  - `test_grants_read.py:369` on SQLite compares a call with itself for 9.3 s: SQLite never reads grants, so both sides take the same path.
- 118 of the 1,443 ids collected without a server can go. Removing small tests saves little time: 25 of the known seconds come from two rows, and the other 116 ids save upkeep, not minutes.

## Verdicts other than Keep

Rows with known seconds first, then by ids saved.

| Tests (path::name or pattern) | Collected | Seconds | Verdict | What it pins | What else pins it, or why nothing depends on it | Lost if acted on | Check owed | Confidence |
|---|---|---|---|---|---|---|---|---|
| `test_fresh.py:800` `test_the_rows_change_no_answer` | 1 | 42.3 | Keep, cheaper | 300 random patterns over 3,000 pending files answer alike with and without the stored signatures | Nothing else found compares signature admission with the matcher over random patterns; `tests/test_native.py:316` pins the signature bytes only | Nothing at 300 files, if the hit count stays inside the test's own bound of 50 to 300 patterns. A second form needs no store: every body the matcher finds is admitted by its signature | Re-tune the bound; the seconds saved are INFERRED | high that it can shrink, medium on the size |
| `test_judgement_answers.py:264` into `:256` | 2 → 1 | 15.7 | Merge | The recorded answer and the recorded statements of 80 cases | Both tests loop over `_cases()` and call `_run_case`, which returns the answer and the statements together (`:256`–`:270`); each throws half away | Nothing: one loop asserts both halves. A case that fails on both shows one first | none | high |
| `test_ranged_reads.py:449` `test_ten_thousand_ranged_paths_keep_the_membership_budget` | 1 | 11.4 | Keep, cheaper | A 10,000-path ranged read stays in budget and moves only its windows | `:335` pins chunking at a reduced budget with 25 paths; only this one holds the declared scale | Nothing for the text half. It writes 10,000 text and 10,000 binary files; the binary half can be 1,000, since its loop already runs at a list budget of 1,000 | none; the saving is INFERRED | medium |
| `test_fresh.py:416` `test_a_batch_writes_its_rows_in_bounded_executions` | 1 | 10.8 | Keep, cheaper | Fresh rows are sent in batches bounded by rows and by bytes | `fresh.py:169`–`:170` in src slices by two module constants, read at call time | Nothing: with the row constant patched to 100, 1,000 and 2,000 files show the same ratio that 10,000 and 20,000 do. The 10,000-file write itself is held by `test_authorized.py:483` | none; the saving is INFERRED | high |
| `test_grants_read.py:369` `test_every_read_verb_answers_the_same_reading_grants_as_sent_them[sqlite]` | 1 → 0 on SQLite; the Postgres legs stay | 9.3 | Thin the parameters | On a server, a caller that reads its grants gets the answers of one that is sent them | On SQLite `_reading` and `listing_read` return `None` whenever the profile's range source is not `unnest` (`rights.py:925`, `:1035` in src), and the test itself asserts that no statement reads grants, so the two calls compared are the same call. `:516` pins that SQLite reads no grant | Only a verb that answers differently twice in a row | none | high |
| `test_grep.py:1894` `test_a_caller_of_many_grants_packs_within_the_depth_budget` | 1 | 8.9 | Keep, cheaper | One packed group stays under SQLite's expression depth | Only this test reaches the depth cap | Nothing: 1,000 grants are made by 1,000 `grant` calls; `_hold` in `test_grants_read.py:1302` stores such rows in one transaction | none; the saving is INFERRED | high |
| `test_listing_bounds.py`, the `storage` fixture (`:59`) | 15 | 5.0 | Keep, cheaper | The paged and cut listings of one tree | The tree is rebuilt for each of 15 tests that only list it | Nothing if the world is made once a module and the page size and clock are still patched per test | none: the one test that writes makes its own store (`:230`) | high |
| `test_authorized.py:587` `test_the_destination_probe_seeks_each_piece_…` | 1 | under 8.7 | Keep, cheaper | The probe's work does not grow with the source | Nothing else counts its virtual-machine steps | A comparison at 1,000 and 2,000 rows shows the same absence of growth, if the planner keeps the same plan there | that the plan is the same at the smaller size | low |
| `test_dialects.py` `:100` `:103` `:120` `:126` `:131` `:143` `:148` `:154` `:200` `:213` `:219` `:224` `:231` `:244` `:251` `:528` `:772` and `test_coherence.py:535` | 18 → 1 | | Merge | Each restates one or a few constants of the profile table | They are copies of the table in src `dialects.py`. Many of the facts are also pinned by what they cause: relabel form `test_labels.py:94`, rarity hint `test_indexing.py:2162`, entry probe `test_pages.py:44`, folded residual `test_reads.py:1731`, stamp lock `test_dialects.py:536` | Nothing if one test holds the declared values as one table. Keep `:137` and `:521` apart (the ledger names them), and `:81`, `:160` and `:238`, which hold relations between fields | none; none of the 18 is in the ledger | high |
| `test_drivers.py:141` `test_an_in_memory_url_is_refused_a_pool_…` | 18 → 3 | | Thin the parameters | Three refused arguments, each on six spellings of an in-memory URL | The six spellings are recognised in one condition (`merge_engine_arguments` in src `drivers.py`) and `:104` runs all six through it. `_require` sets and refuses in one line (`drivers.py:369` in src) | Nothing found. Ledger mutants T52 and T53 are still killed by the three left, and by `test_engine.py:164` | none | high |
| `test_drivers.py:220` `test_autocommit_is_refused_on_every_dialect` | 12 → 4 | | Thin the parameters | Three spellings of autocommit, each on four URLs | The refusal runs before the URL is parsed (src `drivers.py`), so the dialect cannot matter today | Keep three spellings on Postgres and one on SQLite, so moving the check into the SQLite branch still fails. T55, T56 and T57 stay killed | none | high |
| `test_bulk.py:516` `test_a_profile_that_prefers_another_mode_keeps_it_on_any_driver` | 8 → 2 | | Thin the parameters | A mode other than copy is kept | `bulk_insert_mode` has one branch (src `bulk.py:96`–`:98`), whose other arm is `test_copy_is_taken_only_on_the_asyncpg_driver` | Nothing with one `driver` and one `core` case left | none | high |
| `test_grep.py:385` `test_a_corrupt_posting_blob_classifies_internal` | 7 → 1 | | Thin the parameters | Each codec refusal ends a grep as `internal` | One `except ValueError` maps them all (src `grep.py:603`). The classes are pinned in Rust by `decode_refuses_every_malformed_class` (`crates/vfs-core/src/postings.rs:548`) and at the binding by `tests/test_native.py:272` | The end-to-end view of the other six messages | none | high |
| `test_dialects.py:94` and `:107` (four names) | 5 → 1 | | Merge | An unknown dialect gets the floor under its own name | `profile_for` is a dictionary lookup and a fallback, with no branch on a name (src `dialects.py:622`–`:625`) | Nothing. `test_the_tuned_profiles_are_sqlite_and_postgres_alone` already fails if one of the four returns to the table | none | high |
| `test_drivers.py:351` `test_is_refused_when_it_is_built_and_opens_no_connection` | 4 → 1 | | Thin the parameters | The refusals reach `DatabaseStorage`, and no connection opens | The refusals are pinned on the function in the same file; the wiring also by `test_engine.py:148`, `:164` and `:180` | Nothing with one case left for "opens no connection" | none | high |
| `test_drivers.py:158` and `test_any_other_isolation_level_passes_through` | 4 → 2 and 3 → 1 | | Thin the parameters | `creator` refused, and other isolation levels passed, on each dialect | Neither has a dialect branch in `merge_engine_arguments` | Nothing with SQLite and Postgres left for the first and one URL for the second | none | high |
| `test_grep.py:804` and `:944` into `:889` | 3 → 1 | | Merge | A grep whose wall has passed: no row, a truncation, no body fetched, no data on the record | All three make the same call on the same one-file store | Nothing if the four assertions move together | none | high |
| `test_engine.py:542` and `:585` into `:499` | 3 → 1 | | Merge | A mount of another schema format is refused | One inequality judges every version (src `engine.py:707`). Formats 28 and 37 are past numbers with no branch of their own; the format is now 45 | Move the "no `CREATE` is sent" assertion of `:585` into `:499`: nothing else in the group holds it | none | high |
| `test_coherence.py:1176` and `:1194` into `test_failures.py:350` | 3 → 1 | | Merge | A read, and a first touch, that outlive their retries answer a conflict | `test_failures.py:350` stages the same two calls with the same patched `with_retry` | Move `retryable` and the recovery after exhaustion, which only the two hold | none | high |
| `test_engine.py:277` `test_a_sqlite_file_declares_what_its_synchronous_setting_says` | 4 → 2 | | Thin the parameters | The setting read from a live file | `test_durability.py:68` judges all four values with no file | Nothing with one relaxed and one full setting left | none | medium |
| `test_embed.py:754` `test_an_input_refusal_is_read_from_either_place` | 6 → 4 | | Thin the parameters | Three statuses, each in two places | The place is read first and the status is then tested against one set (src `embed.py:101`, `:624`–`:627`), so three statuses in one place and one in the other cover both | Nothing found | none | high |
| `test_core.py:299` `test_a_session_keeps_its_rows_after_a_commit` | 1 | | Remove | `expire_on_commit` is false | Its docstring says no storage session loads an ORM instance, "so nothing else observes it": the setting is free to change | Notice that a setting without effect changed | none | high |
| `test_core.py:284` `test_the_engine_host_is_an_engine_core` | 1 | | Remove | The host's members are the same objects as the core's | It pins class layout, not behaviour; an override that behaves alike fails it | Early notice of a second copy of the engine set-up | none | medium |
| `test_core.py:293` `test_the_engine_cannot_be_replaced` | 1 | | Remove | `engine` has no setter | It is a property (src `core.py:182`); the type checker refuses the assignment, as the test's own `ty: ignore` shows | A runtime refusal for a caller that runs no type checker | none | low |
| `test_coherence.py:857` `test_new_seams_fire_inside_their_verbs` | 1 | | Remove | Four test seams fire | Each seam is used by a test that fails if it is silent: `test_trash.py:1787`, `test_topology.py:297`, `test_coherence.py:385` and `:694` | Nothing | none; not in the ledger | high |
| `test_engine.py:414` `test_first_touch_applies_a_declared_topology_isolation_pin` | 1 | | Remove | By name, that first touch opens its connection at the topology pin | It patches a profile and then asserts the patched field; it passes with the options dropped from src `engine.py:692`. The options are pinned by `test_topology.py:105`–`:117` and their use by verbs by `test_trash.py:1743` | Nothing it holds today. The wiring at first touch is a gap, listed below; a rewrite that spies on the connection's options would earn the name | none (`dialects.py:663` in src is reached by `test_topology.py:109`) | high |
| `test_lexical.py:315` `test_the_declared_format_version` | 1 | | Remove | `INDEX_FORMAT_VERSION` is 4 | It repeats a constant. That a fingerprint change rebuilds is pinned at `:288`, `:298` and `:305`, and that a format change refuses at `test_grep.py:2094` | Notice of a version bump, which is always deliberate | none; not in the ledger | medium |
| `test_pages.py:55` `test_the_module_imports_downward` | 1 | | Remove | `pages` imports none of four modules above it | Imports sit at the top of a file by rule, so a real cycle of `from` imports fails when the package loads (INFERRED) | A message that names the cycle | none | medium |
| `test_coherence.py:124` into `:93` | 2 → 1 | | Merge | A parent destroyed, or moved, before a write lands aborts the write | One guarded update misses in both. The move is the harder case: the row still exists at another path | A guard that catches a moved parent and not a missing one, which one `UPDATE … WHERE` cannot be | a mutant on the bump guard | medium |
| `test_bulk.py:409` into `:659` | 2 → 1 | | Merge | Rows of unlike keys are refused | `:659` gives the same table the same missing key, and an extra key too. SQLite's own mode is the `driver` mode that `:409` pins by patch | Nothing | coverage: src `bulk.py:315`, `:324` and `:333` | high |
| `test_dialects.py:171` into `:110` | 2 → 1 | | Merge | A SQLSTATE in `args[0]` is retryable on the floor | The first assertion of `:110` is the same call on the same value | Nothing | none | high |
| `test_grep.py:782` into `:874` | 2 → 1 | | Merge | The candidate budget truncates the scan tier with a warning | `:874` makes the same cut and also reads the counts | Move the "narrow the pattern" wording | none | high |
| `test_grep.py:1099` into `:1257` | 2 → 1 | | Merge | A store never indexed is served by the scan | `:1257` makes the same call and also asserts that the scan ran | Nothing, with the "no epoch" assertion moved | none | high |
| `test_grep.py:727` into `:300` | 2 → 1 | | Merge | `word_regexp` wraps the pattern | `:300` asks the same of the index side; one test that greps before and after the rebuild holds both | Nothing | none | high |
| `test_engine.py:694` into `test_reads.py:957` | 2 → 1 | | Merge | A verb surfaces the mismatch found at first touch | `:957` does it for `write`, `mkedge`, `rmedge` and `rebuild`; `stat` can join its list | Nothing | none | medium |
| `test_indexing.py:1206` into `:1239` | 2 → 1 | | Merge | Posting inserts are split by the byte cap | Same store and same patch. `:1206` counts stored rows, which do not show a split; `:1239` counts the statements and is the ledger's killer for P20 | Nothing | none | high |
| `test_indexing.py:760` into `:1365` | 2 → 1 | | Merge | An indexable body is stamped indexable | `:1365` asserts it for an indexable body and one that is not | Nothing | none | high |
| `test_pathterms.py:420` into `:377` | 2 → 1 | | Merge | Two terms intersect | Both ask for `src/app/**`. `:377` asserts both segments in every row, which excludes the decoy of `:420`; both are killers of ledger mutant R2 | Move "`/src/app/main.py` is admitted" | none | high |
| `test_lexical.py:469` `test_the_declared_budgets` | 1 → 0 | | Merge | Three budgets equal three numbers | It repeats constants, but it alone fails if one is voided in place, since `:416`, `:438` and `:449` patch them | Nothing if an upper bound on each joins `test_indexing.py:2052`, the form the ledger keeps for P21 | none | medium |
| `test_authorized.py:550`, size 1,000 | 3 → 2 | | Thin the parameters | Statement counts do not follow the rows copied | The same constants are asserted at 10 and 10,000 | A count that rises at 1,000 and falls back by 10,000 | none | high |
| `test_reads.py:697`, the 2,000 case | 2 → 1 | | Thin the parameters | 2,000 patterns make ten fan statements | `:1691` asserts ten for the same 2,000 patterns; the 10,000 case holds the contract | One-session counting at the smaller size | none | medium |
| `test_grep.py:1033` into `:1006` | 2 → 1 | | Merge | A generation that moves once redrives the call | Both patch `current_generation` to answer one ahead on its first call, over the same two files; `:1006` also counts the attempts and the pointers read | Nothing | none | high |
| `test_grep.py:262` into `:1223`, and `:1223` into `:1352` | 3 → 1 | | Merge | A store with nothing pending is served by the index and sends no scan | The three make the same call on a rebuilt store. `:1352` counts the reads of the quiet path | Move the "no scan" spy of `:1223` into `:1352` | none | high |
| `test_grep.py:1231` into `:1378` | 2 → 1 | | Merge | A pending file makes the scan run | Same store, same call; `:1378` counts the scan statements | Nothing | none | high |
| `test_grep.py:251` into `:1249` | 2 → 1 | | Merge | `allow_scan` scans indexed files too | Same body and same call; `:1249` also watches the scan | Nothing | none | high |
| `test_grep.py:606` and `:470` into `:399` | 3 → 1 | | Merge | A name glob, and a directory glob, admit the right file | `:399` makes both calls, before and after a rebuild. A glob that prunes nothing shows in no assertion of `:606` | Nothing | none | high |
| `test_indexing.py:1025` and `:1594` into `:855` | 3 → 1 | | Merge | A rebuild that loses its publish answers a conflict, leaves no rows and frees the lease | All three stage the same rival, pointer 99 at `rebuild:before-publish`, on the same one-file store | Nothing if the two counts and the lease assertion move | none | high |
| `test_reads.py:1397` and `:1420`, the `declared` case | 6 → 4 | | Thin the parameters | One answer under either glob plan | The limits 200 and 10^9 choose the same plan for these one and two patterns; 0 chooses the other | Nothing | none | high |
| `test_reads.py:721` into `:697` | 2 → 1 | | Merge | A chunked glob uses one connection | `:697` asserts one checkout over 50 statements. Chunking by the bind budget, the cause staged in `:721`, is also staged at `:471` and `:531` | A checkout made only where the bind budget cuts | none | medium |
| `test_fresh.py:609` into `:615` | 2 → 1 | | Merge | A pending file its signature rules out is not read | `:615` reads one body of 200 for a word one file holds, so 199 are ruled out | The case where no file at all is admitted, which one more line in `:615` holds | none | high |
| `test_fresh.py:524`, the `under-256k` case | 7 → 6 | | Thin the parameters | The limits on a call's words | `at-256k` holds the bound from below | Nothing | none | high |
| `test_coherence.py:816` into `:543` | 2 → 1 | | Merge | A guard miss redrives where the profile says so | `:543` reaches the same branch (src `writes.py:1111`) through a live store, with no double | Nothing | none | high |
| `test_embed.py:591` into `:743` | 2 → 1 | | Merge | A batch refused for its size is split until it fits | Same 40 files and same caps; `:743` runs them at concurrency 1 | Move "no canary was sent" and "every vector is stored"; splitting beside another batch is then unproven | none | medium |
| `test_embed.py:888`, the `profile` parameter | 4 → 2 | | Thin the parameters | A page of vectors binds one vector a row | The profile only shapes the refusal rows, and the test passes `refused=()`; both cases compile for Postgres | Nothing | none | medium |
| `test_edges.py:189` into `:194` | 2 → 1 | | Merge | A copy makes the mirror edges of its new tree | `:194` makes the same copy, asserts the mirror, and one authored edge | Nothing | none | high |
| `test_links.py:146` into `:104` | 2 → 1 | | Merge | A file that is not Markdown gives no link | `:104` asserts the exact set of edges over the same documents, the text file among them | Move the stamp assertion | none | high |
| `test_pathterms.py:568` `test_exclusions_never_shrink_the_allow_list` | 1 | | Remove | By name, that exclusions remove nothing from the allow list | It passes no exclusion, because the function takes none. It asserts that one admitted path is listed, as `:369` does | Nothing | none; not in the ledger | high |
| `test_membership.py:56` `test_the_predicate_composes_with_other_where_terms` | 1 | | Remove | Two conditions are joined by `AND` | That is SQLAlchemy's behaviour, not the predicate's | Nothing | none; not in the ledger | high |
| `test_indexing.py:814` `test_pending_probe_is_row_presence_not_bare_exists` | 1 | | Remove | A probe is not spelled `SELECT EXISTS (…)` | The rule serves engines that refuse that form (src `indexing.py:1159`–`:1164`); SQLite and Postgres both accept it. Every rebuild runs the probe | The text check that the probe names `indexable` | none; not in the ledger | medium |
| `test_grants_read.py:226` and `:592`, the SQLite ids | 4 | part of 32 | Unsure | On SQLite, filters and listings match the pointwise oracle over 24 worlds | `test_rights.py:163`, `:229` and `:262` compare the glob, the clauses and the range join with the rights over random worlds on SQLite, but not under a scope, nor for paged listings | Possibly a scope or a page edge that admits a hidden row. Settled by two mutants on SQLite: the scope term dropped from the visible set, and the listing's cursor off by one. If another SQLite test kills both, the four ids can go | mutant | medium |

## The Postgres tests and the server legs

What a verdict here is worth. `.github/workflows/test-dialects.yml` runs six jobs. Five run every test marked `postgres`, on servers 15 to 19, in one process (`-n 0`, `:137`), about 1,000 to 1,050 s of tests at the median beside about 210 s of installing. The sixth, psycopg on 19, runs only the tests that list both drivers (`DRIVER_LEGS`, `tests/support/server_schemas.py:74`): 469 s. So one id removed from a server leg is removed five times, and six where both drivers are listed. No timing of a single test on Postgres exists, so no seconds are given.

The area holds 364 ids a server version: 210 that exist only there, 148 of them in `test_races.py`, and 154 that repeat a SQLite id. The count is read from the parameter lists, not collected.

### Postgres ids that can go

| Tests | Ids a version | Verdict | Why the server adds nothing | Lost if acted on | Confidence |
|---|---|---|---|---|---|
| `test_fresh.py` `:334` `:473` `:495` `:524` `:531` `:547` `:829` `:892` `:908` `:919` `:965` `:978` `:986` `:1002` `:1017` `:1025` `:1033` `:1082` `:1092` `:1102` `:1122` `:1140` `:1159` | 32 → 0 | Drop the Postgres leg | The whole file is run twice through one fixture (`:67`). These judge word counting, scoring, regions, splitting, the event loop and the wall, all after the rows are fetched. `fresh.py` in src branches on an engine only in how a signature is tested, and both take that arm | A fault in the shared fetch, which the 60 ids left there still meet | high |
| `test_races.py:387`, the `isolation` parameter | 18 → 9 | Thin the parameters | The patch replaces `op_execution_options` in `backend`. The write and the `mkdir` take `write_execution_options`, and the delete and the move `topology_execution_options` (src `backend.py:2227`, `:2354`, `:2479`); both already give READ COMMITTED (src `dialects.py:552`–`:553`). The two halves run alike | Nothing: the closing reads alone see the patch | high |
| `test_races.py:1948` into `:1872` and `:1373` | 3 → 0 | Merge | Its real assertions sit behind `_unpinned`, true only for a profile with no pinned snapshot, and none is left. On Postgres each case asserts one attempt, as `:1872` does for the same publish | The rewritten-text case, which `:1373` holds | high |
| `test_ranged_reads.py` `generic` halves of `:112` `:124` `:271` `:318`; `:155`, `:308`, `:335`; `:296` both ids | 9 → 0 | Drop the Postgres leg | With slicing off the body is read whole and cut in Python; a bad range sends no statement, as `:296` asserts; `:335` is a small `:449` | Nothing | high |
| `test_grep.py:2051` and `:2074` | 2 → 0 | Drop the Postgres leg | They judge the gram plan and the matcher, which are Rust on both engines | Nothing | high |
| `test_engine.py:322` | 5 → 2 | Thin the parameters | `test_durability.py:109` judges every value without a server; one full and one relaxed value prove the read | Nothing | high |
| `test_engine.py:213` | 1 → 0 | Drop the Postgres leg | The trait comes from the profile constant before any connection | Nothing | high |
| `test_engine.py:1046` into `:1072` | 1 → 0 | Merge | Same assertion, and `:1072` makes it under a role that could not create the schema | Nothing | high |
| `test_fresh.py:609` into `:615` | 1 → 0 | Merge | The merge of the first table, on its server leg | As there | high |
| `test_atomicity.py:134` | 19 → 7 | Thin the parameters | SQLite runs all 19 at `:123`. A call begins and commits through one runner a family, with no engine branch; leave `write`, `delete`, `grant`, `accept_body`, `destroy`, `set_posture` and `rebuild` | A second commit made by one verb on Postgres alone | medium |
| `test_races.py:2622` posture loosened | 12 → 4 | Thin the parameters | Same hold and same comparison as the tightening at `:2584`, which keeps its 12; leave one shape for each seam and writer. A row left too closed hides, and does not leak | A shape that fails only when a posture opens | medium |
| `test_races.py:2525` member removed | 5 → 1 | Thin the parameters | The removal stamps the member, and the fence reads the stamp as at `:2501`, which runs eight verbs | A verb whose fence sees a revoke and not a removal | medium |
| `test_engine.py:1054`, `:1086`, `:1105` into `:1122` | 3 → 0 | Merge | `:1122` stages the same three refusals and more, and checks their words | Nothing if the exact data of the three, the schema and the privilege, moves with them | medium |
| `test_engine.py:1508` | 1 → 0 | Drop the Postgres leg | One insert, alike on both engines; the ledger says of E13 that every create on a fresh store fails without it | Nothing | medium |
| `test_caller_rights.py:149` | 1 → 0 | Drop the Postgres leg | It asserts two fields are absent when not asked for, which Python decides | Nothing | medium |

The first nine rows are 61 ids, the other six 29.

### Postgres tests that stay, by whether the SQL or the locking differs

- Races (`test_races.py`, all but the rows above): stay. SQLite has one writer, so two open transactions, a row lock, a statement that waits and then sees the other's commit, and a deadlock exist only here. No SQLite test can fail for the same fault.
- The retention legs at `test_races.py:2921`, `:2948`, `:2972` and `:2997`: stay on both; the slices lock rows on Postgres and the whole file on SQLite.
- Grants (`test_grants_read.py`, 17 ids): stay on the server. A server statement joins the grants table; SQLite is sent the caller's paths as JSON (src `rights.py:925`, `:1035`). The two texts share almost nothing.
- Caller rights (`test_caller_rights.py`, all but `:149`): stay, for the same reason; `:197` is the check on a server that each rung's write is then refused or served.
- Labels (`:195`, `:372`, `:559`): stay; a posture change takes a shared or an exclusive lock on Postgres alone (src `labels.py:306`, `:558`).
- Commits (`:302` to `:517`) and failures (`:444`, `:452`, `:461`): stay; the loss and the error code come from the server and the driver.
- Ranged reads, engine halves: stay; the slice is cut by `convert_to` on Postgres and by a cast on SQLite.
- `test_fresh.py`, the other 60 ids: stay; the signature test, the bulk copy, the upsert and the locks that pass over a held row differ.
- `test_grep.py:2094`, `:2135`, `:2170`, `test_reads.py:2133`, `test_embed.py:694`: stay; isolation, the statement count or the probe's text differs.
- First touch (`test_engine.py`, the schema and role tests): stay; SQLite has no schema and no role.
- `test_authorized.py:629`, `test_descent.py:125`, `test_history.py:200`, `test_core.py:342`, `test_links.py:313`, `test_coherence.py:1499`, `test_bin_entries_race.py:54`, `test_cli_postgres.py:26`: stay; each is the one server test of a plan, a limit, a driver or a whole path.

### What needs more than one version, or both drivers

- A plan can change with the server's version: `test_grants_read.py:436`, `:467` and `:776`, `test_descent.py:125`, `test_authorized.py:629`. These five are the case for more than one version in this area. The other tests rest on row locks, isolation and error codes, which are the same in 15 to 19 (INFERRED from Postgres's documented behaviour, not from a run).
- The three commit tests on both drivers (`test_commits.py:327`, `:421`, `:517`) raise the loss from the test itself, so psycopg reports nothing in them. `test_caller_rights.py:347` and `test_cli_postgres.py:26` do depend on the driver.

## Kept, by what they pin

| File | Collected | What it pins |
|---|---|---|
| `test_addressing.py` | 7 | Batched address lookups and their chunks |
| `test_atomicity.py` | 21 | A failed call leaves nothing, staged verb by verb |
| `test_attempts.py` | 36 | Attempts run out of a cancelled caller's reach |
| `test_authorized.py` | 56 | The rights fence, its redrives and its cost in statements |
| `test_bin_entries_race.py`, `test_identity_portability.py` | 2 | Many starts on one database; references that survive renumbering |
| `test_bulk.py` | 40 | Bulk insert modes, budgets, and rows identical in each mode |
| `test_caller_rights.py`, `test_membership.py`, `test_ranges.py` | 42 | The SQL each profile renders for rights and membership |
| `test_closing.py`, `test_oneconnection.py`, `test_core.py` | 38 | Closing under cancellation, in-memory sessions that take turns, the engine core |
| `test_coherence.py` | 39 | Guards on parents, claims and restores; false success refused |
| `test_commits.py`, `test_failures.py` | 33 | In-doubt commits, and what a refusal says about the engine's error |
| `test_descent.py`, `test_edges.py`, `test_links.py` | 51 | Edge rows, their mirror, and extracted links |
| `test_dialects.py`, `test_drivers.py`, `test_durability.py`, `test_engine.py` | 260 | Error classification, engine arguments, durability, first touch |
| `test_embed.py` | 62 | The embedding step: refusals, splitting, leases, reuse |
| `test_fresh.py`, `test_grammar_pass.py` | 123 | Signatures and words of pending files; the grammar pool's pass |
| `test_grants_read.py`, `test_ladder.py`, `test_labels.py` | 103 | Grants read or sent, each rung verb by verb, labels and relabels |
| `test_grep.py`, `test_pathterms.py` | 203 | Grep's tiers, budgets, redrives and nomination |
| `test_indexing.py`, `test_lexical.py`, `test_pages.py` | 125 | Rebuild slices, publish, lease, lexical rows |
| `test_integrity.py`, `test_ranged_reads.py` | 42 | Body checks, salvage, ranged windows |
| `test_judgement_answers.py`, `test_modes.py` | 7 | Recorded answers and statements; the executable bit under a rival |
| `test_listing_bounds.py`, `test_history.py`, `test_reads.py` | 146 | Cut and paged listings, histories, the read verbs and glob's fan |
| `test_races.py` | 7 | The races SQLite can stage; the rest is judged in the section above |

Groups that look repetitive and stay:

- `test_ladder.py:577` (15 ids): each verb has its own gate, and one that lost its refusal would fail here alone.
- `test_pathterms.py:249` (34 ids): pure functions, and the id names the pattern that broke.
- `test_fresh.py:632` and `:857` (13 ids): each damage is a separate term of the row's validity.
- `test_authorized.py` closed windows (6 ids): two engines, three windows, on permissions.
- `test_indexing.py:2052`, `test_bulk.py:481` and `:490`: they look like constant checks, but the mutant ledger names them (P21, B8, B3).

## Costly shapes

- One world built per case: `test_judgement_answers.py` makes a store, two directories, five files, two edges, two deletes and two grants for each of 80 cases, about 0.2 s a case. After the merge above, that is the remaining 16 s. Refused cases change nothing and could share a world, but the statement half depends on a cold rights cache, so only the answers could move.
- A read-only world rebuilt per test: `test_listing_bounds.py:59` (measured), and by the same shape `test_pathterms.py:141` and the three fixtures of `test_reads.py` (`:143`, `:753`, `:987`), whose cost is not measured. `test_pathterms.py:494` and `:505` write to theirs and would need their own.
- Scale shown by growth: a count compared between N and 2N needs neither to be 10,000 when the batch constant can be patched. `test_fresh.py:416` is the clear case.
- Grants made one call at a time: `test_grep.py:1793`, `:1861` and `:1894` grant 30, 400 and 1,000 folders through the verb.
- A comparison with itself on SQLite: an `EITHER_ENGINE` test whose two sides differ only on a server. `test_grants_read.py:369` is pure cost there. `:656`, `:699` and `:730` also state the expected names, so their SQLite ids still pin something.
- Large bodies of work repeated on every server version: `test_fresh.py:800` (600 greps) and `:416`, `test_ranged_reads.py:449`, `test_history.py:200`, `test_races.py:2436` with its 10,000-file case, `test_descent.py:125` over 200,000 rows, and the three storms `test_races.py:249`, `:1160` and `:2761`. The changes proposed above for the first three count six times, once on SQLite and once a version. `:2436` can shrink its large case: the statements follow the number of rules, not of files (`test_authorized.py:550`). The storms already read their rounds from `VFS_RACE_STORM_ROUNDS`, so a pull request can run fewer.
- One fixed wait: `test_races.py:222` holds its window for one second by the clock.
- Two tests that hold many: `test_integrity.py:388` and `:438` say in their docstrings that they "cover" paths, and `:438` runs over 200 lines through a dozen unlike cases, with Postgres imitated by a patched profile. They stay, because they hold refusals of damaged bodies and may be the only reach of some lines, but one failure hides the rest.
- The recorded fixture `tests/fixtures/judgements/answers.json` has changed in all seven commits that touch it since it was added, one of them its creation. Its statement half is a change detector: it holds costs, but it is recorded again whenever a statement moves.

## Gaps noticed

- Nothing found checks that first touch opens its connection with the topology options (src `engine.py:692`); `test_engine.py:414` has the name and not the check.
- `target_seek` and `folded_residual` on Postgres, and `vector_distance`, were found only as declared values: a change that kept the answers and lost the plan would pass, apart from the constant test (INFERRED from a search of `tests/` for the field names).
- No test found pairs the signature's admission with the matcher below the storage layer, which is why the 42 s test carries the whole law.

- Dead branches in `test_races.py:1373` and `:1948`: they assert what an engine without a pinned snapshot does, and no such engine is supported.
- `test_races.py:387` meant to try two isolation levels and tries one. If the second matters, the patch belongs on the write and topology options.
- A connection really lost before a commit or inside a statement is staged on asyncpg alone (`test_commits.py:302`, `:373`); no test ends a psycopg connection, while the psycopg job runs the staged ones.
- `test_grep.py:1542` looks for ` OR ` in a statement that one extension arm already satisfies, so it does not show that the arms were joined.

## Not read, or not settled

- Shared support modules under `tests/support/` were read only where a judged test leans on them.
- The seconds of any single test on Postgres are unknown: the legs record a total only. One run with `--durations=0` on one version would show what the 90 ids and the large cases cost.
- The merges of tests not in the mutant ledger rest on reading both bodies; no mutant was run.
- The seconds of most tests are unknown, so the saving of the small merges is not stated.
- Coverage was reasoned from the source, not measured. The one row that owes a coverage check names its lines.
