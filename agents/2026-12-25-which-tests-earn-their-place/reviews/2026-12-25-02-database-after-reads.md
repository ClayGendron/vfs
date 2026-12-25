# tests/storage/database/, the files after test_reads.py: which tests earn their place

Paths below are inside `tests/storage/database/` unless they start with `src/`, `tests/` or `context/`. READ marks a claim taken from the code at the cited line; INFERRED marks one reasoned from it. No test was run.

## Summary

- **Size.** 24 files, 1,235 collected tests without an engine URL, 28,856 lines. Every test body was read, in two passes. With servers there are 163 more: 143 Postgres cases on asyncpg and 20 on psycopg, counted from the decorators and judged in a section of their own.
- **Time.** The recorded run gives seconds for seven of the 24 files: rights 101.2, refresh 91.7, statistics 63.9, writes 61.4, traverse 55.0, trash 50.9, search 37.8, in all 462 s of worker time. Only seven single tests or set-ups have a figure of their own. A dash in the table means no figure is recorded.

| Verdict | Tests judged | Tests that would go | Seconds they cost today | Seconds saved |
|---|---|---|---|---|
| Keep | 974 | 0 | the rest | 0 |
| Thin the parameters | 201 | 179 | not recorded singly | about 25 (INFERRED), nearly all in one function |
| Merge | 13 | 13 | not recorded | not recorded; the two refresh cases build four stores of up to 4,000 files |
| Remove | 10 | 10 | not recorded, each small | under 1 to 2 (INFERRED) |
| Keep, cheaper | 13 | 2 | 84.3 for the six with a figure | about 65 (INFERRED), without the four added in the second pass, which have no figure |
| Unsure | 24 | up to 9 | 11.6, all set-up | none from dropping cases |

- **Finding 1: one function holds 188 of the 1,235 tests, and 15 of its seeds do the work.** `test_traverse.py:438` runs the oracle comparison on seeds 12 to 199. Beside the 12 seeds the fast test already runs, 15 more reach every combination of method, depth and number of starts that the 200 reach.
- **Finding 2: the time is in set-up size, not in the number of tests.** Five functions hold about 84 s of the 462 s, because each writes 10,000 to about 66,000 files to show a budget that the test itself has already patched small, or a threshold that a far smaller store crosses. No contract has to be dropped to save it.
- **Finding 3: there is little dead weight apart from finding 1.** Twenty-three tests are to be merged or removed, because a named neighbour repeats them or they pin something that no longer exists. Most of the area names the fault it guards, and the rights, trash and topology tests are nearly all distinct faults.

- **Changed by the second pass.** Fourteen tests moved from Keep: four to Thin (two pairs, one case of each to go), two to Merge, four to Remove and four to Keep, cheaper. No verdict of the first pass was withdrawn. The moved rows are marked "second pass" in the table.
- **The Postgres cases earn their place.** In 13 of the 163 no fault was found that the server could show and SQLite would not. The rest differ in SQL, locks, plan or driver.

## Verdicts other than Keep

| Tests (path::name or pattern) | Collected | Seconds | Verdict | What it pins | What else pins it, or why nothing depends on it | Lost if acted on | Check owed (coverage, mutant, none) | Confidence |
|---|---|---|---|---|---|---|---|---|
| `test_traverse.py:438` `test_two_hundred_random_digraphs_agree_with_the_oracles` | 188 → 15 | share of 55.0; about 25 saved (INFERRED) | Thin the parameters | Walk and meeting answers equal the oracle's on random graphs | READ: the same body `_agree` (:400) as the 12-seed test at :433, always the system actor and no edge-type filter. A replay of the seed generator and the oracles, without storage, gave 24 walk combinations and 9 meeting shapes over 200 seeds, against 9 and 5 over seeds 0 to 11. Seeds 14, 15, 21, 23, 24, 25, 26, 30, 31, 35, 37, 44, 46, 58 and 174, with the first 12, reach every one. No mutant row names the test | Random graph shapes outside those classes; a rare shape could catch a fault no one has named | none; the seed list must be redrawn if `_random_graph` changes | high |
| `test_trash.py:1220` `test_delete_and_restore_issue_a_flat_number_of_statements[2k]` (second pass) | 1 of 2 | share of 50.9 | Thin the parameters | A delete and a restore of one directory take at most 10 statements each | READ: both cases assert the same bound, not a growth between them. No page of the delete or restore path was found between 1,000 and 2,000 rows, and the key budget is about 32,700. `test_trash.py:1288` and :1311 compare counts at 10, 1,000 and 10,000 targets | A page size set between 1,000 and 2,000 rows that adds many statements | none; the ledger does not name it | medium |
| `test_vector_leg.py:476` `test_a_partial_callers_wide_vector_read_takes_its_engines_shape_without_an_ancestor_walk[10-None]` (second pass) | 1 of 2 | - | Thin the parameters, on SQLite only | A partial caller's vector read joins the visible set once | READ: on SQLite both cases take the one branch that asserts a single fenced statement, and `test_vector_leg.py:408` asserts it again for 20 grants. On Postgres the number of statements follows the grants, so both cases stay there | A SQLite shape chosen by a small number of grants; no such choice was found | mutant: the ones its docstring names, at 100 grants | medium |
| `test_segments.py:192` `test_restore_returns_the_postings_home`, `test_a_batch_delete_flushes_every_targets_postings`, `test_a_batch_restore_returns_every_targets_postings` | 3 | - | Merge into `test_delete_moves_no_posting` (:183) | Postings match the paths after a delete or a restore in place | READ: the comment names a delta that "must flush", from a design in which a delete rewrote paths. A delete now touches no posting (`src/vfs/storage/backends/database/trash.py:37`), and a restore moves them only for a new destination (:1196-1200). `test_trash.py:1239` asserts that neither verb sends a statement on `vfs_segments`; the seeded sequence (:239) also runs single and batched deletes and restores | A named failure for the batch form | none; the ledger's killer in this file is the seeded sequence, which stays | high |
| `test_refresh.py:1057` `test_the_selection_reads_do_not_grow_with_the_corpus` | 2 | share of 91.7 | Merge into `test_the_selection_reads_seek_an_index` (:1042) | The refresh's selection reads cost the same on 1,000 and 4,000 files | READ: :1042 asserts the index and its constraints for the same reads in both statistics states; `TestScale` asserts step growth of at most 1.5 for every statement of a whole pass | The step count of each selection read taken alone | mutant: D12 names these nodes among its killers; replay it against the two that stay | medium |
| `test_topology.py:356` `test_a_transfer_is_refused_where_a_direct_write_is[sqlite-copy, sqlite-move]` | 2 of 5 | - | Thin the parameters | A transfer is refused where a direct write is | READ: the two repeat the `memory` cases on a file store; both are the same `DatabaseStorage` code on SQLite | A fault that shows only with separate connections. This test has no rival, so none is known | mutant: H17 names all five nodes; the three memory nodes also failed under it | medium |
| `test_render.py:152` `test_the_rendering_is_chunked_in_the_same_run` (second pass) | 1 | - | Merge into `test_a_missing_extra_is_unavailable_and_an_install_retries` (:371) | Text rendered after an install is chunked in the same run | READ: :371 runs the same two mounts and asserts the same stamp, hash and chunk count, and a search as well. Only the first state, chunked and not indexable, is its own | Nothing once that line is moved | none; not in the ledger | high |
| `test_session_folder_index.py:280` `test_grep_finds_a_sessions_own_text` (second pass) | 1 | - | Merge into :237 | A session greps its own folder and no other | READ: :237 greps as the same two sessions over the same folders after a pass, and one late file before a pass. The new point here is that no pass has ever run | A grep of a folder before the first index pass; one call to add at the top of :237 | none; not in the ledger | medium |
| `test_render.py:547` `test_a_failing_landing_ends_the_run_classified` (second pass) | 1 | - | Remove | A landing refused by the engine ends the rebuild with that refusal | READ: :707 has the same stub, call and assertions; only the message text differs. The title of :707 promises a row refused twice, which its body does not stage, so it should take this name | Nothing | none; not in the ledger | high |
| `test_search.py:289` `test_a_defective_glob_classifies_invalid` (second pass) | 1 | share of 37.8 | Remove | A malformed glob is `invalid` | READ: :262 sends the same query and glob and asserts the same kind; it is the killer of ledger row N5 and stays | Nothing | none | high |
| `test_search.py:296` `test_the_wall_budget_must_be_positive` (second pass) | 1 | - | Remove | A zero wall budget is refused | READ: :273 ends with the same two lines; it is the killer of ledger row N6 and stays | Nothing | none | high |
| `test_versions.py:301` `test_schema_refuses_v35_mount` (second pass) | 1 | - | Remove | A store of format 35 is refused | READ: `test_engine.py:499` asserts the kind and the same `data` for any other format number, and `test_trash.py:3833` for format 35 itself. Its first line pins the format as 45, which `tests/models/test_rows.py:278` and `tests/support/cursor_contract.py:154` also do, so it must be edited at every format change | The refusal seen through `stat`, not `first_touch` | none; not in the ledger | high |
| `test_topology.py:199` `test_a_seam_with_no_handler_is_a_no_op` | 1 | - | Remove | An unset seam does nothing | READ: :202 calls the seam again after clearing it, and every production write passes unset seams | Nothing | none | high |
| `test_topology.py:222` `test_clearing_an_absent_seam_is_fine` | 1 | - | Merge into :202, as a second `clear` | `clear` on an unset name does not raise | READ: no other test clears an unset seam on purpose; the line is `_handlers.pop(name, None)` in `src/vfs/storage/backends/database/seams.py` | Nothing once the line is moved | none | high |
| `test_topology.py:116` `test_topology_pin_never_borrows_the_op_pin` | 1 | - | Merge into :110 | The topology isolation level differs from the level of other calls | READ: its second assertion repeats :110; only the `REPEATABLE READ` line is its own | Nothing once that line is moved | none | high |
| `test_writes.py:706` `test_nothing_is_written_into_the_trash_view` | 1 | - | Remove | A write or mkdir into the trash view is `invalid` | READ: `test_trash.py:1017` makes the same calls plus a directory entry, and compares the whole set of rows, so a minted `/.vfs` would fail it. `tests/support/storage_contract.py:1041` holds it on every engine | Nothing | none | high |
| `test_writes.py:515` `test_unchanged_directory_reports_the_sibling_bump` | 1 | - | Remove | An unchanged directory reports the version its new child gave it | READ: :678 is the same batch with one more assertion, the version being 2 | Nothing | none | high |
| `test_writes.py:2097` `test_a_staged_entry_carries_no_revive` | 1 | - | Remove | No field of `StagedEntry` has "revive" in its name | READ: it checks that a removed design stays removed by one word, so the same design under another name passes. `test_trash.py:766` pins that the guarded update takes live rows only, and `test_trash.py:772` the created row beside a deleted one | Nothing | none | high |
| `test_trash.py:918` `test_negative_trash_days_refuses_at_construction` | 1 | - | Remove | `trash_days=-1` is refused by the constructor | READ: `test_trash.py:3697` asserts it for the same constructor and four others, with the full message | Nothing | none | high |
| `test_segments.py:85` `test_trash_paths_carry_the_meta_chain` | 1 | - | Remove | The segments of a path under `/.vfs/trash/<hour>/` | READ: `path_segments` has no trash case and the tests above it pin the same function. The path is of an earlier layout; deleted rows now keep their path | Nothing | none | high |
| `test_rights.py:554` `test_a_grant_write_invalidates_its_grantees_cached_resolution` | 1 | - | Merge into :563 | A grant is seen by a caller whose rights were cached | READ: :563 caches ann by a read, grants to ann, asserts the read now succeeds, then revokes and asserts it fails, and also counts compiles | The read refused before the grant, which :563 does not assert; one line to add | none | high |
| `test_rights.py:738` `test_weight_counts_the_pieces_a_view_will_hold` | 1 | - | Merge into :717 | A larger rights view weighs more | READ: :717 opens with `4 * weight(light) < weight(heavy)`. The second assertion here is `weight(wide) == weight(wide)`, which cannot fail | Nothing | none | high |
| `test_traverse.py:490` `test_traverse_stops_with_wall_truncation_warning_when_deadline_expires` | 1 | - | Merge into :505 | A walk past its deadline is cut and says so | READ: :505 lets the clock run out at every read in turn, the first included, for both walks and two callers, and asserts the severity and the message | Nothing found | none | medium |
| `test_statistics.py:548` `test_the_step_runs_uncapped` | 1 | - | Merge into :350 | The statistics step reads every row, not a sample | READ: :350 asserts the full counts on a copy of the same large store. What is new here is the mask bit and `analysis_limit` being 0 | Nothing once the two lines are moved | mutant: set the cap bit and run :350 | medium |
| `test_refresh.py:1355` `test_the_rebuilds_unrendered_count_seeks[mixed-analyzed]` | 1 of 2 | share of 91.7 | Thin the parameters | The unrendered count seeks an index | READ: ledger row D21 records that only `text-own-statistics` fails when the hint is deleted | A change that breaks the mixed store alone; none is recorded | none | high |
| `test_statistics.py:962` `test_a_page_of_a_name_glob_is_one_seek_of_the_name_index[20000]` | 1 of 2 | share of 63.9 | Thin the parameters | A glob for one name seeks the name index | READ: the test checks plans and one statement a page, each with and without statistics, at both sizes | A plan that turns only at the larger size (INFERRED to be possible, since the statistics carry row counts) | mutant: run the two mutants its docstring names at 2,000 | medium |
| `test_refresh.py:505` `TestBounds::test_no_statement_grows_with_the_dirty_set_or_the_live_set` | 1 | 24.1 | Keep, cheaper: about 1,000 files, with the parameter budget patched down by the same factor | No refresh or read statement outgrows its budget | READ: the membership budget is patched to 64, so 1,000 files are already 16 chunks. Only the check against the real parameter budget needs 10,000 rows, and that budget can be patched too | The real cap on this path; other 10,000-file tests keep it | mutant: D2 and D6 at the smaller size | medium |
| `test_traverse.py:318` `test_ten_thousand_seeds_issue_the_declared_statement_count` | 2 → 1 | 22.0 | Keep, cheaper: ask both budgets of one store | The declared number of statements at 10,000 seeds | READ: the two cases build the same 20,000 files and 19,999 edges, and the budget is patched only after they are written | Nothing | none | high |
| `test_writes.py:2239` `test_a_key_for_every_row_adds_no_statement` | 2 → 1 | 10.1 for the large case | Keep, cheaper: one case of about 2,500 files | A required vid adds no statement and a stale one writes nothing | READ: the test patches the in-list budget to 1,000, so 2,500 files are three chunks; 100 files are one | The count at 10,000 files; `test_writes.py:2305` (edit) and `test_trash.py:1982` (delete) keep keyed batches at that size | mutant: the two its docstring names | medium |
| `test_statistics.py::test_two_writers_crossing_together_analyze_once`, `test_another_pooled_connection_is_replaced_after_a_second_crossing` | 2 | 28.1 | Keep, cheaper: cross the threshold with fewer files | One statistics pass for two writers; an old connection replaced after a later pass | READ: they write 2,875 and then 30,000 files a writer (:436-449, :463-466). A table is due when an index has no statistics while it holds rows, or when its size moves about tenfold, and one-file writes set off a pass elsewhere in the file (:570, :792, :1180). INFERRED: tens of files and then ten times as many cross twice | A plan asserted by the second test may need its present size | mutant: F1 and F2; then the plan assertion at the new size | medium |
| `test_rights.py:1909`, `:1937`, the two page-boundary tests with 999 files | 2 | share of 101.2 | Keep, cheaper: patch `_SUBTREE_PAGE` | A second row at one path is never skipped at a page boundary | READ: the direct test at :1962 already patches the page to 2 | Nothing if the colliding rows still straddle the page | mutant: page by path alone and see both fail | medium |
| `test_replays.py:695` `test_the_codec_keeps_every_answer_equal`, `:1032` `test_a_stored_answer_reads_back_as_its_verbs_type` (second pass) | 2 | - | Keep, cheaper: build the lawful answers once for the module | Every keyed answer survives storage, and reads back as its verb's type | READ: `_lawful_answers()` (:566) writes a 10,000-file batch at :634. :695 calls it once and :1032 twice, the second time only for its first answer, so three such batches are written where one serves | Nothing; the answers are read and not changed | none | high |
| `test_versions.py:319` `test_appends_keep_their_tails` (second pass) | 1 | - | Keep, cheaper: about 25 appends a file, not 200 | An append stores its tail, with a whole copy every tenth version | READ: 600 one-file appends for three kinds of body. The interval is 10, so 25 appends give three whole copies and the boundaries on both sides | A fault that needs a long chain of tails; the whole copy bounds a chain at 10 | none | medium |
| `test_session_changes.py:916` `test_the_read_is_one_statement_whatever_the_life_holds` (second pass) | 1 | - | Keep, cheaper: about 1,000 rows, not 50,000 | A page read is one statement | READ: it asserts one `SELECT` a page and the page length of 100, not cost; the plans are pinned at :925 on SQLite and :944 on Postgres | Nothing the assertions can show | none | high |
| `test_rights.py:1289` `test_a_scoped_anonymous_call_leaks_nothing_under_either_posture_order` | 24 | 11.6, all in one shared fixture | Unsure | A scoped anonymous call shows nothing hidden, for each verb, plan, posture order and pattern | READ: the reference is non-empty only for the plain pattern with private roots. INFERRED: where the gate refuses the whole call it does so before the plan is chosen, so nine cases repeat another | Permission cover, for almost no time | A mutant that leaks in one plan alone, run against all 24; the nine go only if none is its sole killer | low |

## Kept, by what they pin

| File | Collected | Kept | What the kept tests pin |
|---|---|---|---|
| `test_traverse.py` | 232 | 41, and the 15 seeds | Walks, meetings, pruning, statement counts, deadline cuts, partial callers |
| `test_trash.py` | 134 | 131 | Delete, restore, destroy and retention; races at named seams; path ceilings; statement counts |
| `test_rights.py` | 115 | 87 | Compiled rights against an oracle, the cache, posture changes in flight, group closure, history |
| `test_search.py` | 113 | 111 | Ranking against an oracle, the overlay on unindexed rows, cuts and their records, partial callers; 18 or more ledger rows |
| `test_writes.py` | 111 | 106 | Statement counts, conflicts and re-drives, rows judged at commit, size budgets |
| `test_session_changes.py` | 70 | 69 | The per-session change record: paging, plans, limits, visibility |
| `test_replays.py` | 65 | 63 | Request keys: what is kept, what is refused, races between two sends, expiry |
| `test_topology.py` | 56 | 48 | Move and copy: rights at the destination and the rows, the lock row, races |
| `test_refresh.py` | 46 | 41 | The partial index pass: equality with a rebuild, flat cost, refusals; most of ledger rows D1 to D30 |
| `test_render.py` | 45 | 43 | Rendering under a lease, limits, rows changed while rendering |
| `test_statistics.py` | 34 | 29 | When the statistics step runs, cancellation, plans under each statistics state |
| `test_segments.py` | 32 | 28 | Postings mirror the paths after each verb and after a seeded sequence |
| `test_slices.py`, `test_session_folder_purge.py` | 48 | 48 | Byte ranges at the engines' integer limits; history slices; folder purge |
| `test_vector_leg.py`, `test_sqlite_vec.py` | 40 | 38 | The vector leg, and the extension's load, probe and refusals |
| `test_session_folder_index.py`, `test_versions.py`, `test_roads.py`, `test_schemas.py`, `test_signals.py` | 74 | 71 | Folder index, version storage, roads to a shared path, schema refusals, ranking signals |
| `test_version_reads.py`, `test_subtree_range.py`, `test_write_checks.py` | 20 | 20 | Reads of old versions, the subtree range, checks before a write |

- **The random-world rights tests stay** (`test_rights.py:164, 229, 259, 379, 421, 461`). Each compares a different form of the rule: compiled, cached, rendered as SQL. A permission fault in one form is invisible to the others.
- **The many cases of the answer codec in `test_replays.py` stay.** The 13 refused shapes and the 10 bad records are distinct shapes, and they cost no storage.
- **The Postgres session doubles stay** (`test_replays.py:1657-1692`, `test_writes.py:1280-1360`). The live Postgres legs cover some of the same ground, but the doubles are what a run without a server has.

- **The re-drive cases for a rival insert stay** (`test_writes.py:729-1167`, `:1750-1880`, `:2073`). Several patch in the arm that catches a duplicate key, which only an unsupported engine takes; SQLite and Postgres both use the upsert arm. They cover shipped code that no supported engine reaches, so their worth follows the worth of that arm.

## The Postgres cases

Counts are of Postgres cases alone, taken from the decorators; "psycopg" is the second driver. "Can differ" means that the SQL, the locks, the plan or what the driver returns can differ from SQLite for the fault the test guards.

| Group | Cases (asyncpg, psycopg) | Can the engines differ | Verdict |
|---|---|---|---|
| `test_session_changes.py`, the `storage` fixture | 64, 0 | Yes for most: rows go in by COPY, a life has an advisory lock, pages use a row comparison. No for `:1007`, `:1022` and `:1661`, where the call under test is stubbed before any SQL, and `:536`, where the repeat is dropped in Python before the write | Keep 60; those four add nothing |
| `test_session_changes.py`, Postgres only (:944 to :1423) | 11, 0 | Yes: advisory locks, COPY, index plans | Keep |
| `test_replays.py:1328, 1369, 1468, 1547, 1568, 1812` | 9, 9 | Yes, wholly: a lock wait bounded by `lock_timeout`, and row locks in place of one writer | Keep |
| `test_replays.py:1231, 1269, 1758` | 3, 3 | Yes, a little: bytes through each driver, rollback, chunked deletes | Keep |
| `test_replays.py:1198`, three old formats | 3, 3 | Not between formats: the statement is one `SELECT`, and the format is judged in Python after it | Thin to one format on each driver: 4 go |
| `test_replays.py:1406` | 1, 1 | No: the claim is stubbed to raise before its SQL | SQLite alone will do: 2 go |
| `test_rights.py:2082` to `:2304`, group closure | 10, 0 | Yes: upserts and recursive reads | Keep |
| `test_rights.py:1382`, `:2552` | 4, 1 | Yes: the plan over deleted rows; COPY against INSERT inside one transaction | Keep |
| `test_rights.py:2901` | 1, 1 | No: it asserts that no SQL is sent, and imitates the Postgres isolation option on every engine | SQLite alone will do: 2 go |
| `test_session_folder_index.py` | 8, 0 | Yes: how the hidden folders are kept out of each search leg | Keep |
| `test_session_folder_purge.py:436, 453, 470` | 4, 0 | Yes: real races between connections | Keep |
| `test_slices.py` | 8, 2 | Yes: casts, byte functions, how large bodies are stored, row comparison | Keep |
| `test_search.py:2254, 2284`, `test_vector_leg.py:476`, `test_signals.py:307` | 6, 0 | Yes: a bound array against JSON, and a statement a clause against a fenced join | Keep |
| `test_versions.py:791, 1258`, `test_writes.py:139, 2183` | 5, 0 | Yes: an update joined to `VALUES` against `executemany`, and the lock on the label | Keep |
| `test_trash.py:2180, 3582, 4250` | 3, 0 | Yes for the plan and range of :4250 and the bulk insert of :2180. :3582 has the same SQL but shows two processes on one server | Keep |
| `test_trash.py:3797` | 1, 0 | No: one plain read or update of a row that is missing | SQLite alone will do: 1 goes |
| `test_subtree_range.py:261`, `test_sqlite_vec.py:254` | 2, 0 | Yes: a generic plan, and the extension's install | Keep |

- **In all, 13 of the 163 could go**: four of `test_session_changes.py`, six of `test_replays.py`, two of `test_rights.py`, one of `test_trash.py`. Confidence is medium; each still runs on SQLite. The gain is one schema made and dropped for each, so this is not where the Postgres jobs' minutes are.
- **Ten files have no Postgres case of their own**: `test_traverse.py`, `test_topology.py`, `test_refresh.py`, `test_statistics.py`, `test_segments.py`, `test_render.py`, `test_schemas.py`, `test_roads.py`, `test_version_reads.py` and `test_write_checks.py`. What they pin reaches Postgres only through tests in other areas, which this list does not judge.

## Costly shapes

- **Files deleted one call at a time.** `_seek_store` (`test_refresh.py:985`) and `_seeded_store` (:1178) delete a tenth of the store with one `delete` call a file, 100 to 400 calls a store. One batched delete gives the same rows.
- **`TestScale` in `test_refresh.py` builds stores of 1,000 and 4,000 files for each of four cases.** Ledger rows D19, D20 and D25 need different cases, so all four stay; a prepared store copied to each case would save the repeated writes.
- **A first crossing is always 2,875 files.** `CROSSING_ROOTS` is 115 roots of 25 files (`tests/support/statistics_store.py:25`), and 12 places in `test_statistics.py` use it. The two costliest are in the table; the same cut may serve the others that assert no plan.
- **The leak fixture sets postures one at a time** on more than 200 roots, for two orders (11.6 s). Fewer roots may do, since the limit they must exceed is already patched in that module. The deadline check that reads every 64 paths sets a floor.
- **Two 10,000-file twins.** `test_writes.py:2305` and `test_trash.py:1982` each write a plain and a keyed set of 10,000. They stay as the area's proof at the supported batch size.

- **The version check seeds 50 overwrites it does not need** (`test_versions.py:738`, run on each engine). It asserts that four calls send no `SELECT` on the version table, which two overwrites show as well.
- **The Postgres plan test writes 10,000 files twice** (`test_subtree_range.py:261`), once for each spelling of the range.

## Gaps noticed

- **The random graph comparison never runs as a caller with partial rights** (`test_traverse.py:400`). Partial callers are tested on hand-made graphs only. Moving some of the freed seeds to such a caller would add more than the 173 seeds dropped.
- **A restore to a new path has no mirror check.** `src/vfs/storage/backends/database/trash.py:1200` moves postings there. `test_trash.py:3222` shows that glob and grep find the moved file, which would not show a stale posting left behind, and `test_segments.py` has no such case.
- **The seeded mirror sequence does not check that its verbs succeed** (`test_segments.py:239`). A generator that drifted into refusals would still pass.
- **One test hangs on a private attribute.** The tap in `test_hidden_point_read_fetches_no_secret_body_bytes` (`test_rights.py:1537`) reads the cursor's `_rows`, and may see nothing if a driver drops it (INFERRED).

- **Some tests pack five to ten separate facts, and the first failure hides the rest:** `test_trash.py:2673, 2796, 3331, 3503, 3833, 3901, 4065`, `test_topology.py:753, 1011, 1112`, `test_slices.py:679`, `test_replays.py:1901`. Their names list the facts. Nothing is lost while they pass; a failure costs more to read.
- **Two rights tests assert less than their titles say.** `test_rights.py:3326` checks that a tight budget returns a `Resolution`, and not that it is the right one. `test_rights.py:3267` ends with seven glob calls whose answer is only checked for success, so a hidden path in one of them would pass.
- **Three names mislead:** `test_render.py:707` (no second refusal is staged), `test_trash.py:570` (its title says a create mints nothing, and it asserts three version rows), and `test_segments.py:192`.

## Not read, or not settled

- **Nothing in the area is unread.** Every test body in the 24 files was read. The `tests/support/` modules were read where a test leans on them, not whole.
- **The Postgres verdicts come from reading alone.** No server was started, and the 163 were counted from the decorators, not collected.
- **The history gives little.** `git log -S` ends for most of these tests at one commit, fd07f056 of 2026-12-05, which brought them in together, so the reason each was first written is not recorded there.
- **Every saving in seconds is INFERRED** except the figures quoted from the recorded run. No mutant and no coverage run was made; the table names where one is owed.
