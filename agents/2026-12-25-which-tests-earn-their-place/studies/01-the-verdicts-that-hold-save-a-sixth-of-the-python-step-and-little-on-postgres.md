# The verdicts that hold save a sixth of the Python step and little on Postgres

Written on 2026-12-26. Eight readings judged every test from its text alone ([how the tests were judged](../reviews/2026-12-25-00-how-the-tests-were-judged.md)). This study checks their verdicts by running them. EXECUTED means run here, on a shared four-core machine at `42df3736` with Python 3.13 and Postgres 19. READ means read in a file. INFERRED means reasoned from the other two. Every figure is EXECUTED unless it says otherwise. The scripts, lists, faults and recordings are in [spikes/01](../spikes/01/README.md). No test was edited or deleted.

## 1. The answer

- **Most verdicts hold.** 2,130 tests can go from the Python leg with nothing else changed, and 1,888 more once a named change is made to the tests that stay. That is 4,018 of 17,504.
- **They save a sixth of the time, not a quarter.** The whole suite took 891 s, and 731 s without them: 18% less. By the recorded seconds of each test it is 15%. The Python step would fall from 1,300 s to between 1,065 and 1,105 s (INFERRED).
- **Three rows hold nearly half of the seconds.** The in-memory conformance class is 192 s, and two paging tests of `tests/mcp/test_reply.py` are 99 s. Most other rows remove many tests that cost almost nothing.
- **On Postgres they save about 3%.** The psycopg leg is the exception: 22%, from one row.
- **The two kinds of saving add up.** With the cheaper-tests patches as well, the same suite took 553 s against 891 s, 38% less.
- **Five verdicts were refuted, and six more hold only in a smaller form.** In nearly every case the test was the only one to fail for a fault, or the only cover of a line.

In one line: act on the first three rows and the psycopg row for time, and on the rest for fewer tests to read.

## 2. What the steps would take

Seconds of one CI step. The base figures are the 1,300, 1,000 and 469 s of the cheaper-tests study. Nothing is counted twice: the set's seconds are taken from recordings made with the patches on.

| Step | Today | Verified alone | Verified and conditional | Cheaper tests alone | Cheaper tests and verified | All of it | How it is known |
|---|---|---|---|---|---|---|---|
| Python, by the share of recorded seconds | 1,300 | 1,150 | 1,105 | 1,055 | 930 | 900 | INFERRED from recordings |
| Python, by the wall of whole runs | 1,300 | - | 1,065 | 1,065 to 1,160 | - | 805 | EXECUTED here: 891, 731 and 553 s; scaled to CI by share |
| Postgres, asyncpg | 1,000 | 975 | 965 | 540 | 525 | 525 | INFERRED from recordings; whole runs took 1,107 and 1,011 s, 9% less, of which 3% is the tests that go and the rest is noise |
| Postgres, psycopg | 469 | 365 | 360 | 235 | 180 | 180 | INFERRED from recordings |

- **The whole runs were made with coverage on, four workers, one boot, in this order:** 731, 553 and 891 s. An earlier pair on the same boot, with the first form of the set, took 1,034 and 890 s, 14% less. The machine's speed moves by about 15% within a boot, so the share of recorded seconds is the safer figure.
- **"Cheaper tests alone" is the other study's own range**, 1,065 to 1,160 s. Its patches took 18% off in one pair of runs and 11% in another.
- **The lines lost.** With nothing deselected coverage is 100% of 48,144 lines. With the final set deselected it is one line short, `src/vfs/mcp_servers/directory.py:753`, which the condition of `06-server-down` puts back.
- **One test failed in the run with the patches:** `tests/scripts/test_docs_site.py::test_the_docs_app_is_no_part_of_the_package`. It asks git about the tree, and that run was made in a copy that is no git repository. It is no effect of the patches or of the set.

## 3. What was found

### Totals

| Leg | Status | Tests | Recorded seconds saved |
|---|---|---|---|
| Python | Verified | 2,130 | 467 |
| Python | Verified with a condition | 1,888 | 135 |
| Python | Both | 4,018 | 602 of 3,993 |
| Postgres, asyncpg | Verified | 82 | 28.5 |
| Postgres, asyncpg | Both | 136 | 37 of 1,083 |
| Postgres, psycopg | Verified | 278 | 115 |
| Postgres, psycopg | Both | 303 | 120 of 522 |

- **How strong each "verified" is.** Of the 467 s verified on the Python leg, 421 s are in 27 rows for which faults were put into a copy of `src/` as well. The other 148 rows, 49 s, were tried by coverage alone: no line lost its cover, and the test cited as staying was not tried against a fault. The column "Faults tried" says which.
- **A fold runs every case still.** It turns many ids into one test with a loop. Only the set-up and teardown of the ids is counted as saved.

### The faults

140 faults were put in, one at a time, with the set deselected in its first form, all rows of high and medium confidence. The Postgres faults were put in with the final set deselected, and all 11 were caught. A hang counts as caught.

| Faults | Tried | Caught without the set | Caught only by the set | Caught by no test |
|---|---|---|---|---|
| Ledger rows, and the in-memory store | 42 | 41 | 0 | 1 |
| Faults that tests of the set came with | 13 | 9 | 2 | 2 |
| What a thinned row could miss, first book | 55 | 47 | 5 | 3 |
| The same for the largest rows | 19 | 16 | 1 | 2 |
| The Postgres legs | 11 | 11 | 0 | 0 |
| All | 140 | 124 | 8 | 8 |

- **Caught only by the set.** With the final set deselected instead, all eight are caught. Each had moved its row: see "Refuted" below and the conditions of the first table.
- **Caught by no test at all, with every test running.** `HO-create-new`: the shell host asks for a new file and is given an existing one. `FX-bump-live`: the parent's version is raised on a deleted row. `GO-holed-unscoped`: one arm of the visible set loses its scope. These three are gaps. `D25`, `TR-claim-tie`, `TR-union-root`, `FX-walk-wall` and `GO-road-shown-whole` may change no answer, which was not settled.

### The in-memory conformance class

- The claim is that 16 of its 901 tests can answer differently from the SQLite class. Taken word for word it is too narrow: with one fault 236 tests of the class failed. What matters is whether the 16 fail for each fault that only the class sees, and they do.
- Five faults were put into the code that only the in-memory store runs. Two broke the serialized sessions, one the shared connection, and two the close.
- **No fault was seen by a test of the class outside the 16 alone.** Without serialized sessions 236 failed, 10 of them among the 16. A close that does not wait failed `test_a_close_waits_for_the_transaction_in_hand_and_no_later_one_begins`, one of the 16. A close whose gate stays open hung that same test. The other two were each caught by one test of `tests/storage/database/test_oneconnection.py` and by no test of the class.
- By itself the class takes 150 s of worker time for 901 tests, against 208 s for the SQLite class. So the leg said to be light costs 0.17 s a test and the other 0.23 s.

### The two waits of twenty seconds

- **They are the two tests patch 6 of the cheaper-tests study changes.** They are `tests/kernel_store/test_store.py::test_a_mount_read_returns_while_the_store_writer_is_held` and `tests/test_call_log_losses.py::test_a_writer_that_never_landed_a_flush_is_not_seen`.
- **What waits on what (EXECUTED, by a trace of each call and each `BEGIN IMMEDIATE`).** The test holds the SQLite writer on purpose. The first `grep` or `ls` of a file system starts a write of the `/bin` entries, and that write waits for the held writer: four tries of five seconds. The read itself waits in `_tools_ready` (`src/vfs/base.py`) for that write, 20.36 and 20.32 s. The first `read` took 0.02 s, and every read after the first took 0.02 s or less.
- **The suite makes the wait long.** The product waits one second at most (`TOOLS_START_WAIT_MS`), and `tests/conftest.py::_unbounded_budgets` lifts that bound. With the shipped bound the same calls took 1.02 and 1.01 s, and both tests passed in 7 s.
- **What it means for the product.** Once for each start, the first `ls` or `grep` can wait up to one second behind a held writer. `AGENTS.md` says that a read never waits on a writer. The wait is bounded and deliberate, and it is an exception to that rule all the same. No test holds the bound.

### The largest claims, timed by themselves

One process unless it says otherwise, on a quiet machine.

| Test | In the whole suite, s | By itself, s |
|---|---|---|
| `TestMemoryConformance`, 901 tests, four workers | 195 | 150 |
| `TestSqliteConformance`, 901 tests, four workers | 247 | 208 |
| `test_two_hundred_random_digraphs_agree_with_the_oracles`, 188 seeds | 20.5 | 17.1 |
| `tests/results/test_paging.py`, 1,000 seeds and 11 more | 1.1 | 0.9 |
| `test_a_step_with_a_list_is_one_call_of_its_verb`, 7 cases | 199.5 | 183 |
| `test_ten_thousand_tools_rights_and_page_counts` | 40.6 | 33.0 |
| `test_the_roots_alone_plan_is_index_served`, SQLite, which builds the plan store | 44.1 | 29.2 |
| `test_the_rows_change_no_answer`, SQLite | 44.2 | 24.1 |
| `test_no_statement_grows_with_the_dirty_set_or_the_live_set` | 23.6 | 19.9 |
| `test_the_check_asks_one_rungs_at_for_every_tool` | 20.8 | 16.1 |
| `test_two_writers_crossing_together_analyze_once` | 20.0 | 11.3 |
| `test_each_verbs_statements_are_unchanged` | 15.8 | 15.0 |

Two claims of the readings fall here. The 1,000 paging seeds cost one second, so folding them is for the count and not for the time. The compiler warm-up of `ranx` was thought to cost up to 38 s, and `test_harness.py:141` took 6.9 s.

### Tests that came with a fix

The full history was fetched, 1,646 commits. For each test of a Merge or Remove row the commit that added it was found, and 50 rows hold a test whose commit names a fault (`history.tsv.gz`).

- **Put back and still caught:** the guard of a parent's version, a refused batch of texts that is split, the tail fetch, a walk with no wall, merged results, a read whose retries are spent. These tests may go.
- **Put back and caught by nothing else:** `test_first_touch_retry_exhaustion_classifies_conflict` and `test_classifier_redrive_mode_raises_for_any_miss`. Both stay.
- **Not put back:** the other faults, behind rows of small cost, among them `05-no-hang`, `08-empty-renders`, `08-format-45`, `04-kernel-name` and `03-heals`. The rows' own cited tests assert the same words (READ).
- `test_engine.py:414` (`01-topology-pin`) came with a fix and can no longer see its fault: first touch does not use the options it reads (READ).

## 4. Every action that holds, most seconds first

`Row` is the key used in `spikes/01/lists` and `results/rows.tsv`; `rows.py` holds the exact ids of each. Seconds are recorded worker seconds. A dash means that the leg does not run the tests.
| Row | Tests | Verdict | SQLite ids | Postgres ids | psycopg ids | Python leg, s | Postgres leg, s | psycopg leg, s | Faults tried | Status | Reading |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `03-memory` | `tests/storage/test_conformance.py::TestMemoryConformance`, all but the 16 of reading 03 | Thin | 885 | - | - | 192.1 | - | - | 6 | Verified | 03 conformance |
| `03q-psycopg` | `tests/storage/test_conformance.py::TestPostgresPsycopgConformance`, the 273 of reading 03 | Thin | - | - | 274 | - | - | 113.7 | 4 | Verified | 03 conformance |
| `06-versions-text` | `tests/mcp/test_reply.py::test_versions_page_every_version_once_by_the_keys_in_the_text_of_a_text_only_revision` | Thin | 24 | - | - | 51.7 | - | - | 3 | Verified | 06 mcp |
| `06-two-files` | `tests/mcp/test_reply.py::test_a_versions_batch_of_two_files_pages_every_version_once_in_either_order` | Thin | 20 | - | - | 47.0 | - | - | 4 | Verified | 06 mcp |
| `03-plan-store` | `tests/storage/test_conformance.py::TestSqliteConformance::test_the_roots_alone_plan_is_index_served`, `test_the_scope_fan_plan_is_index_served` and 3 more | Thin | 5 | - | - | 44.1 | - | - | 7 | Verified with a condition: the system actor joins test_statistics.py:993 | 03 conformance |
| `07-language` | `tests/shell/test_host.py::test_a_language_case_runs_on_the_vfs_host_as_on_the_reference_host` | Thin | 226 | - | - | 30.8 | - | - | 7 | Verified | 07 shell and programs |
| `01-grants-oracle-sqlite` | `tests/storage/database/test_grants_read.py::test_a_view_that_reads_grants_admits_what_the_pointwise_oracle_admits`, `test_a_listing_names_the_children_and_the_roads_the_pointwise_oracle_names` | Thin | 4 | - | - | 28.8 | - | - | 7 | Verified: of seven faults of the scope, the owner and the page, five were caught by other SQLite tests and two by no test at all; the Postgres ids stay | unsure, 01 database a to reads |
| `07-grep-cases` | `tests/shell/test_programs.py::test_a_grep_or_find_case_runs_on_the_vfs_host_as_bash_recorded_it` | Thin | 48 | - | - | 19.5 | - | - | 5 | Verified | 07 shell and programs |
| `02-traverse-seeds` | `tests/storage/database/test_traverse.py::test_two_hundred_random_digraphs_agree_with_the_oracles` | Thin | 170 | - | - | 18.6 | - | - | 12 | Verified with a condition: seeds 13, 28 and 39 stay beside the fifteen: three faults of the walk were caught by no seed of the fifteen | 02 database after reads |
| `03-edit-equals` | `tests/storage/test_conformance.py::TestSqliteConformance::test_edit_equals_read_then_a_guarded_write`, `test_edit_equals_read_then_a_guarded_write` and 2 more | Thin | 30 | 15 | 15 | 4.9 | 6.1 | 6.9 | - | Verified | 03 conformance |
| `01-judgements` | `tests/storage/database/test_judgement_answers.py::test_each_verbs_statements_are_unchanged` | Merge | 1 | - | - | 15.8 | - | - | - | Verified with a condition: one loop asserts both halves | 01 database a to reads |
| `02-selection-reads` | `tests/storage/database/test_refresh.py::TestSeeks::test_the_selection_reads_do_not_grow_with_the_corpus` | Merge | 2 | - | - | 12.3 | - | - | 3 | Verified | 02 database after reads |
| `01-grants-self` | `tests/storage/database/test_grants_read.py::test_every_read_verb_answers_the_same_reading_grants_as_sent_them` | Thin | 1 | - | - | 9.9 | - | - | 1 | Verified | 01 database a to reads |
| `04-write-formula` | `tests/base/test_write_at_scale.py::test_a_ten_thousand_entry_write_issues_the_statements_the_formula_names`, `test_a_ten_thousand_entry_write_that_states_the_bit_issues_the_statements_the_formula_names` | Merge | 2 | - | - | 9.2 | - | - | - | Verified with a condition: two assertions move | 04 base |
| `01p-fresh` | `tests/storage/database/test_fresh.py::TestWhatAWriteSends::test_the_values_of_a_large_text_are_made_off_the_event_loop`, `test_no_write_runs_a_grammar` and 21 more | Remove | - | 32 | - | - | 9.1 | - | 1 | Verified: stays on SQLite | 01 database a to reads |
| `07-occupied` | `tests/shell/test_occupied_targets.py::test_a_bytes_row_lands_byte_for_byte_and_stays_bytes`, `test_a_refused_step_of_a_replacement_is_reported_and_leaves_both_files` and 8 more | Thin | 37 | - | - | 8.6 | - | - | 6 | Verified | 07 shell and programs |
| `08-bm25-gate` | `tests/ranking/test_harness.py::TestBaseline::test_bm25_holds_the_gate_on_vfs_native` | Merge | 1 | - | - | 6.9 | - | - | - | Verified with a condition: the metrics are rewritten in Python | 08 smaller areas |
| `08-top10-statistics` | `tests/ranking/test_harness.py::TestDeterminism::test_the_ordered_top10_pin_holds_on_sqlite_with_statistics`, `test_the_hybrid_ordered_top10_pin_holds_in_memory_with_statistics` | Merge | 2 | - | - | 6.3 | - | - | 1 | Verified | 08 smaller areas |
| `02-unrendered` | `tests/storage/database/test_refresh.py::TestScale::test_the_rebuilds_unrendered_count_seeks` | Thin | 1 | - | - | 6.2 | - | - | 1 | Verified | 02 database after reads |
| `03-vid-left` | `tests/storage/test_conformance.py::TestSqliteConformance::test_a_change_names_the_row_it_left`, `test_a_change_names_the_row_it_left` and 2 more | Merge | 18 | 9 | 9 | 1.8 | 1.9 | 2.5 | - | Verified with a condition: one assertion moves | 03 conformance |
| `07-javascript` | `tests/programs/test_javascript_runs.py::test_one_stored_file_imports_another`, `test_how_a_run_ends` and 3 more | Fold | 25 | - | - | 6.1 | - | - | - | Verified with a condition: one test loops over every case | 07 shell and programs |
| `04-policy-trash` | `tests/base/test_policies.py::test_trash_address_on_a_mount_shows_policy_the_original_path`, `test_bare_trash_root_of_a_mount_is_judged_as_the_mounts_root` and 1 more | Thin | 10 | - | - | 5.2 | - | - | - | Verified with a condition: the deep mount keeps one address a test | 04 base |
| `02-name-glob-20000` | `tests/storage/database/test_statistics.py::TestPlannerStatistics::test_a_page_of_a_name_glob_is_one_seek_of_the_name_index` | Thin | 1 | - | - | 5.0 | - | - | - | Verified | 02 database after reads |
| `05-no-hang` | `tests/test_suite_guards.py::test_a_run_with_no_hang_leaves_no_file` | Merge | 1 | - | - | 4.8 | - | - | - | Verified with a condition: the assertion joins a quiet child run | 05 top level |
| `06-images` | `tests/mcp/test_wire.py::test_cli_image_inline_at_exact_budget_across_revisions`, `test_cli_image_over_budget_falls_back_to_placeholder` and 3 more | Thin | 16 | - | - | 4.5 | - | - | - | Verified | 06 mcp |
| `01p-member` | `tests/storage/database/test_races.py::TestRightsAtCommit::test_a_membership_removal_committed_inside_the_window_is_seen` | Thin | - | 4 | - | - | 4.0 | - | 1 | Verified | 01 database a to reads |
| `01p-ranged` | `tests/storage/database/test_ranged_reads.py::test_a_text_range_serves_the_whole_characters_it_touches`, `test_a_data_range_serves_the_raw_bytes` and 6 more | Thin | - | 9 | - | - | 3.8 | - | 1 | Verified: stays on SQLite | 01 database a to reads |
| `03-storage-six` | `tests/storage/test_conformance.py::TestSqliteConformance::test_move_into_itself_is_invalid`, `test_move_into_itself_is_invalid` and 22 more | Merge | 12 | 6 | 6 | 0.8 | 1.2 | 1.4 | - | Verified with a condition: `rows == ()` moves | 03 conformance |
| `04-search-grep` | `tests/base/test_search_merge.py::test_search_and_grep_keep_the_same_files_of_the_paths_handed_on` | Merge | 9 | - | - | 3.3 | - | - | - | Verified with a condition: the grep comparison and the `rs` case move | 04 base |
| `08-merge-floors` | `tests/ranking/test_harness.py::TestArms::test_the_merge_floors_are_recorded` | Remove | 1 | - | - | 3.2 | - | - | - | Verified | 08 smaller areas |
| `06-undecodable` | `tests/mcp_servers/test_encoded_replies.py::test_a_reply_that_cannot_be_decoded_leaves_another_callers_call_in_flight` | Thin | 44 | - | - | 3.0 | - | - | 4 | Verified | 06 mcp |
| `03-destroy-rungs` | `tests/storage/test_conformance.py::TestSqliteConformance::test_only_the_system_actor_destroys_below_read_write`, `test_only_the_system_actor_destroys_below_read_write` and 2 more | Thin | 6 | 3 | 3 | 1.0 | 0.9 | 1.0 | - | Verified | low, 03 conformance |
| `01p-loosened` | `tests/storage/database/test_races.py::TestRightsAtCommit::test_a_row_minted_across_a_posture_loosening_is_no_more_closed_than_the_standing_posture` | Thin | - | 8 | - | - | 2.8 | - | 1 | Verified with a condition: one shape for each seam and writer | 01 database a to reads |
| `01p-isolation` | `tests/storage/database/test_races.py::TestCascadeAfterALateCreate::test_a_cascade_leaves_no_row_the_create_made_beneath_it` | Thin | - | 9 | - | - | 2.7 | - | 1 | Verified | 01 database a to reads |
| `08-oracle-budget` | `tests/pattern_matching/test_matcher_parity.py::TestEngineParity::test_budgeted_scans_match_unbudgeted_on_the_pure_engine`, `test_budgeted_pure_scans_match_the_authority` and 9 more | Remove | 70 | - | - | 2.7 | - | - | - | Verified | 08 smaller areas |
| `04-keys-faces` | `tests/base/test_dispatch.py::test_each_key_reaches_only_its_mutating_storage_call` | Thin | 24 | - | - | 2.5 | - | - | - | Verified with a condition: filled below | 04 base |
| `01-destination-1000` | `tests/storage/database/test_authorized.py::TestCost::test_the_destination_judgment_reads_rules_never_rows` | Thin | 1 | - | - | 2.5 | - | - | 1 | Verified | 01 database a to reads |
| `05-import-mcp` | `tests/test_package.py::test_importing_vfs_loads_no_mcp_types`, `test_importing_vfs_loads_no_mcp_serve` | Merge | 2 | - | - | 2.2 | - | - | - | Verified | 05 top level |
| `04-tmp-rights` | `tests/base/test_session_folder.py::test_no_right_is_stored_at_or_beneath_tmp` | Thin | 12 | - | - | 2.1 | - | - | - | Verified with a condition: each operation once, each path once | 04 base |
| `03-anonymous-verbs` | `tests/storage/test_conformance.py::TestSqliteConformance::test_anonymous_is_unauthenticated_on_every_verb_of_a_private_mount`, `test_anonymous_is_unauthenticated_on_every_verb_of_a_private_mount` and 2 more | Fold | 34 | 17 | 17 | 0.4 | 0.8 | 0.9 | - | Verified with a condition: one test loops over every case | 03 conformance |
| `07-utils` | `tests/programs/test_word_runs.py::test_each_word_of_utils_runs_over_a_relative_name` | Fold | 14 | - | - | 2.1 | - | - | - | Verified with a condition: one test loops over every case | 07 shell and programs |
| `04-fork-refused` | `tests/base/test_session_fork.py::test_each_refused_argument_sends_no_statement` | Fold | 10 | - | - | 2.0 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `08-hash-seed` | `tests/models/test_lexical.py::TestTokenizer::test_output_is_identical_across_hash_seeds` | Remove | 1 | - | - | 1.8 | - | - | - | Verified | 08 smaller areas |
| `06-main-module` | `tests/mcp/test_command.py::test_python_m_vfs_mcp_help_matches_serve_help` | Merge | 1 | - | - | 1.7 | - | - | - | Verified with a condition: only :734 goes; :760 is the one cover of `src/vfs/mcp/__main__.py` | 06 mcp |
| `06-resources` | `tests/mcp/test_serve.py::test_cli_endpoint_rejects_resource_methods`, `test_verbs_endpoint_rejects_resource_methods` and 2 more | Thin | 8 | - | - | 1.6 | - | - | - | Verified | 06 mcp |
| `07-pandas` | `tests/programs/test_limit_runs.py::test_pandas_reads_a_csv_within_the_default_budget` | Remove | 1 | - | - | 1.6 | - | - | - | Verified | 07 shell and programs |
| `03-lookup` | `tests/storage/test_conformance.py::TestSqliteConformance::test_lookup_replay_misses_an_unused_key_in_one_select`, `test_lookup_replay_misses_an_unused_key_in_one_select` and 6 more | Merge | 4 | 2 | 2 | 0.4 | 0.4 | 0.6 | - | Verified | 03 conformance |
| `06-serve-stated` | `tests/mcp/test_serve.py::test_serve_refuses_a_keyword_in_the_same_words_beside_a_name_and_beside_a_value`, `test_serve_refuses_a_keyword_an_http_transport_value_already_states` | Remove | 13 | - | - | 1.4 | - | - | - | Verified | 06 mcp |
| `03-cancel-hosts` | `tests/storage/test_cancelled_call.py::TestACallerCancelledByATimeLimitAndByACancelScope::test_the_scope_knows_its_cancellation_and_what_follows_it_runs`, `test_the_caller_is_raised_the_cancellation_it_was_cancelled_with` and 2 more | Thin | 9 | - | - | 1.2 | - | - | 2 | Verified with a condition: filled below | 03 conformance |
| `01-corrupt-posting` | `tests/storage/database/test_grep.py::TestOverlayPartition::test_a_corrupt_posting_blob_classifies_internal` | Thin | 6 | - | - | 1.2 | - | - | - | Verified | 01 database a to reads |
| `04-page-sizes` | `tests/base/test_listing_cursor.py::test_ls_pages_one_directory_with_its_mount_point`, `test_tree_pages_across_the_mount_beneath_it` | Thin | 4 | - | - | 1.1 | - | - | - | Verified | 04 base |
| `08-paging-seeds` | `tests/results/test_paging.py::TestFrontierPage::test_drained_pages_equal_the_whole_listing` | Fold | 999 | - | - | 1.1 | - | - | 2 | Verified with a condition: one test loops over every case | 08 smaller areas |
| `05-garbage` | `tests/test_params.py::test_garbage_classifies_invalid_with_zero_dispatch` | Thin | 38 | - | - | 1.0 | - | - | 14 | Verified | 05 top level |
| `03-bad-page` | `tests/storage/test_conformance.py::TestSqliteConformance::test_a_bad_page_is_refused_before_any_read`, `test_a_bad_page_is_refused_before_any_read` and 2 more | Fold | 16 | 8 | 8 | 0.2 | 0.4 | 0.4 | - | Verified with a condition: one test loops over every case | 03 conformance |
| `06-serve-cannot` | `tests/mcp/test_serve.py::test_serve_refuses_a_keyword_a_transport_value_cannot_take` | Remove | 8 | - | - | 0.9 | - | - | - | Verified | 06 mcp |
| `04-guard-shapes` | `tests/base/test_session_guard.py::test_a_batch_in_every_shape_the_file_system_takes_is_held` | Thin | 4 | - | - | 0.8 | - | - | - | Verified | 04 base |
| `03-anonymous-private` | `tests/storage/test_conformance.py::TestSqliteConformance::test_anonymous_is_unauthenticated_on_a_private_mount`, `test_anonymous_is_unauthenticated_on_a_private_mount` and 2 more | Merge | 2 | 1 | 1 | 0.3 | 0.3 | 0.3 | - | Verified | 03 conformance |
| `03-heals` | `tests/storage/test_conformance.py::TestSqliteConformance::test_a_write_over_a_damaged_file_heals_it`, `test_a_write_over_a_damaged_file_heals_it` and 2 more | Merge | 2 | 1 | 1 | 0.2 | 0.2 | 0.3 | - | Verified with a condition: the read-back moves | 03 conformance |
| `06-lacks-keyword` | `tests/mcp/test_serve.py::test_serve_rejects_invalid_stdio_options`, `test_serve_rejects_invalid_http_options` | Thin | 4 | - | - | 0.8 | - | - | - | Verified | 06 mcp |
| `03-damaged-copy` | `tests/storage/test_conformance.py::TestSqliteConformance::test_a_copy_of_a_damaged_file_is_damaged_the_same_way`, `test_a_copy_of_a_damaged_file_is_damaged_the_same_way` and 2 more | Merge | 2 | 1 | 1 | 0.2 | 0.2 | 0.3 | - | Verified with a condition: the error's kind moves | 03 conformance |
| `04-rewind-turn` | `tests/base/test_session_rewind.py::test_an_unlawful_turn_id_is_refused_before_any_statement` | Thin | 5 | - | - | 0.7 | - | - | - | Verified | 04 base |
| `01-fan-2000` | `tests/storage/database/test_reads.py::TestPatternFan::test_contract_scale_pattern_batch_chunks_within_budget` | Thin | 1 | - | - | 0.7 | - | - | - | Verified | 01 database a to reads |
| `03-search-no-grant` | `tests/storage/test_conformance.py::TestSqliteConformance::test_search_accepts_an_authority_and_applies_no_grant`, `test_search_accepts_an_authority_and_applies_no_grant` and 2 more | Remove | 2 | 1 | 1 | 0.1 | 0.2 | 0.3 | - | Verified | 03 conformance |
| `04-if-vids` | `tests/base/test_dispatch.py::test_if_vids_go_to_the_mount_of_each_key`, `test_write_if_vids_with_no_entries_is_invalid` and 3 more | Merge | 5 | - | - | 0.6 | - | - | - | Verified | 04 base |
| `08-bad-after` | `tests/kernel_store/test_turns.py::test_a_bad_after_and_a_bad_limit_are_each_refused_before_a_statement` | Thin | 18 | - | - | 0.6 | - | - | - | Verified | 08 smaller areas |
| `01p-synchronous` | `tests/storage/database/test_engine.py::TestDurability::test_a_postgres_mount_declares_what_synchronous_commit_says` | Thin | - | 3 | - | - | 0.6 | - | 1 | Verified | 01 database a to reads |
| `01-input-refusal` | `tests/storage/database/test_embed.py::TestRefusals::test_an_input_refusal_is_read_from_either_place` | Thin | 2 | - | - | 0.6 | - | - | - | Verified | 01 database a to reads |
| `02-vector-10` | `tests/storage/database/test_vector_leg.py::test_a_partial_callers_wide_vector_read_takes_its_engines_shape_without_an_ancestor_walk` | Thin | 1 | - | - | 0.6 | - | - | - | Verified | 02 database after reads |
| `08-retired-names` | `tests/lint/test_code_shape.py::test_src_names_no_removed_answer_type`, `test_src_and_readme_hold_no_agents_namespace` and 2 more | Remove | 4 | - | - | 0.5 | - | - | - | Verified | 08 smaller areas |
| `08-harness-own` | `tests/ranking/test_harness.py::TestFixture::test_beir_loader_skips_when_the_cache_is_absent`, `test_the_uninformative_prior_control_is_recorded` and 1 more | Remove | 3 | - | - | 0.5 | - | - | - | Verified | 08 smaller areas |
| `04-classify` | `tests/base/test_dispatch.py::test_classify_no_paths_sweeps_table_and_skips_incapable`, `test_classify_region_scopes_owner_and_unscopes_deeper_binds` and 6 more | Merge | 8 | - | - | 0.5 | - | - | - | Verified | 04 base |
| `03-cancelled-read` | `tests/storage/test_cancelled_call.py::TestACancelledRead::test_a_cancelled_call_opens_no_second_connection`, `test_a_stat_cancelled_inside_a_statement_leaves_the_file_readable` and 1 more | Merge | 3 | - | - | 0.5 | - | - | 4 | Verified | 03 conformance |
| `01p-refused-roles` | `tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_role_without_create_is_refused_naming_the_schema_and_the_privilege`, `test_a_role_that_may_not_create_tables_is_refused_naming_create` and 1 more | Merge | - | 3 | - | - | 0.5 | - | 1 | Verified with a condition: the exact data of the three moves | 01 database a to reads |
| `01-globs-admit` | `tests/storage/database/test_grep.py::TestScopedNomination::test_an_unbounded_glob_arm_falls_back_whole`, `test_a_composed_glob_confines_the_scan_to_its_subtree` | Merge | 2 | - | - | 0.4 | - | - | - | Verified | 01 database a to reads |
| `08-context-shapes` | `tests/lint/test_context_shape.py::test_the_marker_allowlist_only_shrinks`, `test_the_unwrap_script_exists` | Remove | 2 | - | - | 0.4 | - | - | - | Verified | 08 smaller areas |
| `01-nothing-pending` | `tests/storage/database/test_grep.py::TestOverlayPartition::test_rebuilt_content_serves_from_the_index_side`, `test_empty_overlay_skips_the_scan_statement` | Merge | 2 | - | - | 0.4 | - | - | - | Verified with a condition: the 'no scan' spy moves | 01 database a to reads |
| `04-chat-stacks` | `tests/base/test_session_turns.py::test_each_chat_stacks_requests_make_the_turns_its_row_says` | Thin | 2 | - | - | 0.4 | - | - | - | Verified | 04 base |
| `08-behind-memory` | `tests/kernel_store/test_behind.py::test_the_task_runs_in_a_context_of_its_own`, `test_rows_put_in_one_turn_ride_one_flush` and 8 more | Thin | 11 | - | - | 0.4 | - | - | - | Verified | 08 smaller areas |
| `02-delete-2k` | `tests/storage/database/test_trash.py::TestScale::test_delete_and_restore_issue_a_flat_number_of_statements` | Thin | 1 | - | - | 0.4 | - | - | - | Verified | 02 database after reads |
| `02-transfer-sqlite` | `tests/storage/database/test_topology.py::TestDestinationsAreJudged::test_a_transfer_is_refused_where_a_direct_write_is` | Thin | 2 | - | - | 0.4 | - | - | 1 | Verified | 02 database after reads |
| `06-limit-maximum` | `tests/mcp/test_tools.py::test_listing_tool_schema_clamps_limit_maximum` | Fold | 2 | - | - | 0.4 | - | - | - | Verified with a condition: one test loops over every case | 06 mcp |
| `07-trav` | `tests/shell/test_programs.py::test_a_verb_with_no_unix_name_is_one_call_of_its_verb_as_the_caller` | Thin | 1 | - | - | 0.4 | - | - | - | Verified | 07 shell and programs |
| `02-render-chunked` | `tests/storage/database/test_render.py::TestRenderings::test_the_rendering_is_chunked_in_the_same_run` | Merge | 1 | - | - | 0.3 | - | - | - | Verified with a condition: 'chunked and not indexable' moves | 02 database after reads |
| `04-tool-edge` | `tests/base/test_tool_edges.py::test_a_deleted_file_hides_its_edge_and_a_restore_returns_it` | Merge | 1 | - | - | 0.3 | - | - | - | Verified | low, 04 base |
| `04-turn-type` | `tests/base/test_session_turns.py::test_a_turn_id_that_is_no_str_raises_type_error_and_sends_no_statement` | Fold | 2 | - | - | 0.3 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `03-walk-three` | `tests/storage/test_conformance.py::TestTraverseStatements::test_a_neighborhood_walk_of_depth_three_is_five_statements` | Merge | 1 | 1 | - | 0.1 | 0.2 | - | - | Verified with a condition: the count of five moves | 03 conformance |
| `01-lost-publish` | `tests/storage/database/test_indexing.py::TestReclaim::test_a_cas_loser_reclaims_its_own_built_epoch`, `test_a_lost_publish_still_releases_the_lease` | Merge | 2 | - | - | 0.3 | - | - | - | Verified with a condition: two counts and the lease assertion move | 01 database a to reads |
| `01-split-batch` | `tests/storage/database/test_embed.py::TestRefusals::test_a_batch_refused_for_its_size_is_split_until_it_fits` | Merge | 1 | - | - | 0.3 | - | - | 2 | Verified with a condition: 'no canary was sent' and 'every vector is stored' move | 01 database a to reads |
| `07-cut-grep` | `tests/shell/test_search_bounds.py::test_a_cut_short_grep_prints_its_rows_says_so_once_and_exits_2` | Merge | 1 | - | - | 0.3 | - | - | - | Verified with a condition: a `-rl` line and the whole message join test_programs.py:823 | 07 shell and programs |
| `06-exits-one` | `tests/mcp/test_reply.py::test_a_line_that_exits_one_is_not_a_tool_error` | Merge | 2 | - | - | 0.3 | - | - | - | Verified | 06 mcp |
| `06-version-lines` | `tests/mcp/test_reply.py::test_a_whole_versions_page_ends_its_text_with_one_more_line_for_each_key`, `test_a_cut_versions_page_ends_its_text_with_the_key_behind_the_last_row_it_shows` and 1 more | Thin | 9 | - | - | 0.3 | - | - | - | Verified | 06 mcp |
| `02-postings-home` | `tests/storage/database/test_segments.py::TestTopologyMirror::test_restore_returns_the_postings_home`, `test_a_batch_delete_flushes_every_targets_postings` and 1 more | Merge | 3 | - | - | 0.3 | - | - | - | Verified | 02 database after reads |
| `06-compressed` | `tests/mcp_servers/test_encoded_replies.py::test_a_compressed_refusal_is_answered_as_the_plain_one` | Thin | 6 | - | - | 0.2 | - | - | - | Verified | 06 mcp |
| `04-exclusion-meta` | `tests/base/test_glob_namespace.py::test_exclusion_never_reveals_meta` | Remove | 1 | - | - | 0.2 | - | - | - | Verified | 04 base |
| `04-owners` | `tests/base/test_authority.py::test_a_reserved_owner_refuses_the_whole_write_before_any_storage` | Thin | 10 | - | - | 0.2 | - | - | - | Verified | 04 base |
| `06-nonzero` | `tests/mcp/test_wire.py::test_cli_nonzero_completion_keeps_is_error_false` | Thin | 1 | - | - | 0.2 | - | - | - | Verified | 06 mcp |
| `01-pending-scans` | `tests/storage/database/test_grep.py::TestOverlayGate::test_unencoded_rows_run_the_scan` | Merge | 1 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `01p-stamp-seed` | `tests/storage/database/test_engine.py::test_provisioning_seeds_the_everyone_stamp` | Remove | - | 1 | - | - | 0.2 | - | 1 | Verified: stays on SQLite | 01 database a to reads |
| `01-generation-once` | `tests/storage/database/test_grep.py::TestEpochLadder::test_a_moved_pointer_redrives_the_call_once` | Merge | 1 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `05-native-four` | `tests/test_native.py::TestSeamGate::test_the_live_extension_speaks_the_expected_protocol`, `test_builder_and_tokenizer_come_from_the_engine` and 2 more | Merge | 4 | - | - | 0.2 | - | - | - | Verified | 05 top level |
| `01-posting-cap` | `tests/storage/database/test_indexing.py::TestPostingBatches::test_posting_inserts_split_by_byte_cap` | Merge | 1 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `01-not-markdown` | `tests/storage/database/test_links.py::TestExtraction::test_non_markdown_bodies_are_never_read` | Merge | 1 | - | - | 0.2 | - | - | - | Verified with a condition: the stamp assertion moves | 01 database a to reads |
| `07-redirection` | `tests/shell/test_host.py::test_a_command_never_runs_before_its_refused_redirection` | Merge | 1 | - | - | 0.2 | - | - | - | Verified with a condition: the line becomes a sixth parameter | 07 shell and programs |
| `01p-schema-made` | `tests/storage/database/test_engine.py::TestSchemaAtFirstTouch::test_a_pre_made_schema_gets_no_schema_statement` | Merge | - | 1 | - | - | 0.2 | - | 1 | Verified | 01 database a to reads |
| `06-schema-copies` | `tests/mcp/test_schemas.py::test_output_schema_returns_independent_object_on_structured_revisions` | Thin | 71 | - | - | 0.2 | - | - | 2 | Verified | 06 mcp |
| `01-indexable-stamp` | `tests/storage/database/test_indexing.py::TestEligibilityGates::test_eligible_content_is_stamped_indexable` | Merge | 1 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `01-allow-scan` | `tests/storage/database/test_grep.py::TestRefusalGate::test_allow_scan_after_rebuild_still_scans_everything` | Merge | 1 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `01-synchronous` | `tests/storage/database/test_engine.py::TestDurability::test_a_sqlite_file_declares_what_its_synchronous_setting_says` | Thin | 2 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `04-scoped-grep` | `tests/base/test_grep_namespace.py::test_scoped_grep_reaches_across_the_seam` | Remove | 1 | - | - | 0.2 | - | - | - | Verified | 04 base |
| `01-old-format` | `tests/storage/database/test_engine.py::TestFirstTouch::test_a_database_at_format_28_is_refused_at_first_touch`, `test_a_mount_of_the_earlier_format_is_refused` | Merge | 2 | - | - | 0.2 | - | - | - | Verified with a condition: 'no CREATE is sent' moves | 01 database a to reads |
| `06-subset` | `tests/mcp/test_serve.py::test_subset_tools_selection_filters_verbs_endpoint` | Merge | 1 | - | - | 0.2 | - | - | - | Verified | 06 mcp |
| `06-failed-write` | `tests/mcp_servers/test_reply.py::test_a_failed_write_keeps_no_block` | Remove | 1 | - | - | 0.2 | - | - | - | Verified | 06 mcp |
| `01-under-256k` | `tests/storage/database/test_fresh.py::TestWhichWritesCountWords::test_a_call_past_a_limit_counts_no_words_for_any_file` | Thin | 1 | - | - | 0.2 | - | - | - | Verified | 01 database a to reads |
| `06-hundred` | `tests/mcp_servers/test_add_mcp.py::test_a_hundred_servers_connect` | Remove | 1 | - | - | 0.1 | - | - | - | Verified | low, 06 mcp |
| `02-session-grep` | `tests/storage/database/test_session_folder_index.py::test_grep_finds_a_sessions_own_text` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: one grep before any pass | 02 database after reads |
| `01-signature-none` | `tests/storage/database/test_fresh.py::TestGrepReadsOnlyWhatASignatureAdmits::test_a_word_no_pending_file_holds_reads_no_body` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: one more line for a word no file holds | 01 database a to reads |
| `06-uncompressed` | `tests/mcp_servers/test_encoded_replies.py::test_a_server_that_would_compress_is_asked_not_to` | Thin | 3 | - | - | 0.1 | - | - | - | Verified | 06 mcp |
| `01-seams-fire` | `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_new_seams_fire_inside_their_verbs` | Remove | 1 | - | - | 0.1 | - | - | 1 | Verified | 01 database a to reads |
| `05-before-returning` | `tests/test_call_log_losses.py::test_no_verb_call_sends_a_kernel_store_statement_before_returning` | Merge | 1 | - | - | 0.1 | - | - | - | Verified | 05 top level |
| `04-rmdir-evidence` | `tests/base/test_mounts.py::test_remove_mount_rmdir_failure_raises_mount_error_with_evidence` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: `errors[0].kind` moves | 04 base |
| `04-first-calls` | `tests/base/test_bin_entries.py::test_the_first_calls_share_one_start` | Merge | 1 | - | - | 0.1 | - | - | - | Verified | 04 base |
| `02-walk-deadline` | `tests/storage/database/test_traverse.py::test_traverse_stops_with_wall_truncation_warning_when_deadline_expires` | Merge | 1 | - | - | 0.1 | - | - | 2 | Verified | 02 database after reads |
| `01-wall-passed` | `tests/storage/database/test_grep.py::TestBudgets::test_wall_time_budget_truncates_between_stages`, `test_an_expired_deadline_fetches_no_content_at_all` | Merge | 2 | - | - | 0.1 | - | - | - | Verified with a condition: four assertions move | 01 database a to reads |
| `02-grant-cache` | `tests/storage/database/test_rights.py::test_a_grant_write_invalidates_its_grantees_cached_resolution` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: the read refused before the grant | 02 database after reads |
| `04-bin-mount` | `tests/base/test_mounts.py::test_no_storage_is_mounted_at_bin` | Remove | 2 | - | - | 0.1 | - | - | - | Verified | 04 base |
| `01-exclusions-shrink` | `tests/storage/database/test_pathterms.py::TestAllowListSeam::test_exclusions_never_shrink_the_allow_list` | Remove | 1 | - | - | 0.1 | - | - | - | Verified | 01 database a to reads |
| `01-glob-plan` | `tests/storage/database/test_reads.py::TestScopeChannel::test_an_unmarked_pattern_never_admits_a_meta_row_under_either_plan`, `test_an_unmarked_pattern_never_admits_a_tombstoned_meta_row_under_either_plan` | Thin | 2 | - | - | 0.1 | - | - | - | Verified | 01 database a to reads |
| `06-hints` | `tests/mcp/test_schemas.py::test_tool_annotations_hints_match_op_kind` | Thin | 66 | - | - | 0.1 | - | - | 2 | Verified with a condition: the `search` case stays on every revision, or one test loops over the revisions | 06 mcp |
| `01-copy-mirror` | `tests/storage/database/test_edges.py::TestTopologyMirror::test_copy_mints_rows_for_the_fresh_tree` | Merge | 1 | - | - | 0.1 | - | - | - | Verified | 01 database a to reads |
| `01-topology-pin` | `tests/storage/database/test_engine.py::TestFirstTouch::test_first_touch_applies_a_declared_topology_isolation_pin` | Remove | 1 | - | - | 0.1 | - | - | - | Verified | 01 database a to reads |
| `05-pure-builder` | `tests/test_native.py::TestBuilderContract::test_add_after_drain_refused`, `test_empty_builder_drains_nothing` and 6 more | Remove | 8 | - | - | 0.1 | - | - | - | Verified | 05 top level |
| `01-mismatch-surfaces` | `tests/storage/database/test_engine.py::TestFirstTouch::test_ops_surface_the_mismatch_refusal` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: `stat` joins the list of the test that stays | 01 database a to reads |
| `03-not-keyed` | `tests/storage/test_conformance.py::TestSqliteConformance::test_keyed_call_refuses_a_verb_that_is_not_keyed`, `test_keyed_call_refuses_a_verb_that_is_not_keyed` and 2 more | Remove | 2 | 1 | 1 | 0.0 | 0.0 | 0.0 | - | Verified | 03 conformance |
| `05-cannot-start` | `tests/test_grammar.py::test_a_pool_that_never_had_a_worker_answers_none`, `test_a_pool_that_had_a_worker_raises_a_shortage` | Thin | 8 | - | - | 0.1 | - | - | - | Verified | 05 top level |
| `02-landing` | `tests/storage/database/test_render.py::TestLanding::test_a_failing_landing_ends_the_run_classified` | Remove | 1 | - | - | 0.1 | - | - | - | Verified | 02 database after reads |
| `01-word-regexp` | `tests/storage/database/test_grep.py::TestOutputModes::test_word_regexp_wraps_the_compiled_pattern` | Merge | 1 | - | - | 0.1 | - | - | - | Verified | 01 database a to reads |
| `04-exec-storage` | `tests/base/test_exec_scripts.py::test_a_storage_that_declares_exec_is_still_handed_the_call` | Remove | 1 | - | - | 0.1 | - | - | - | Verified | 04 base |
| `04-two-tables` | `tests/base/test_history.py::test_versions_shell_builtin_rejects_bad_limit`, `test_a_path_that_is_not_a_mount_point_raises_and_installs_nothing` | Fold | 5 | - | - | 0.1 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `01-candidate-budget` | `tests/storage/database/test_grep.py::TestBudgets::test_candidate_budget_truncates_with_a_warning` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: the 'narrow the pattern' wording moves | 01 database a to reads |
| `01-never-indexed` | `tests/storage/database/test_grep.py::TestSnapshotState::test_grep_before_any_rebuild_serves_from_the_scan_side` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: the 'no epoch' assertion moves | 01 database a to reads |
| `08-bytes-repr` | `tests/results/test_render.py::TestBinaryPlaceholder::test_no_arrangement_prints_a_bytes_repr_or_base64` | Fold | 58 | - | - | 0.1 | - | - | - | Verified with a condition: one test loops over every case | 08 smaller areas |
| `06-no-schema` | `tests/mcp/test_schemas.py::test_output_schema_omitted_on_text_only_revisions` | Thin | 46 | - | - | 0.1 | - | - | 1 | Verified | 06 mcp |
| `06-server-down` | `tests/mcp_servers/test_directory.py::test_the_warning_of_a_server_that_is_down` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: both depths go into the test that stays; `mcp_servers/directory.py:753` loses its cover otherwise | 06 mcp |
| `05-cli-refused` | `tests/test_cli.py::test_a_database_refused_at_first_connect_exits_config_in_one_line` | Thin | 12 | - | - | 0.1 | - | - | - | Verified | 05 top level |
| `06-cli-payloads` | `tests/mcp/test_line_tool.py::test_call_cli_refuses_invalid_payload_without_dispatch` | Thin | 23 | - | - | 0.1 | - | - | - | Verified | 06 mcp |
| `04-trash-address` | `tests/base/test_trash_view.py::test_a_refusal_of_a_trash_address_names_the_address_the_caller_sent` | Fold | 30 | - | - | 0.1 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `02-sibling-bump` | `tests/storage/database/test_writes.py::TestWriteMechanics::test_unchanged_directory_reports_the_sibling_bump` | Remove | 1 | - | - | 0.1 | - | - | - | Verified | 02 database after reads |
| `01-two-terms` | `tests/storage/database/test_pathterms.py::TestAllowListSeam::test_the_intersection_excludes_a_term_overlap_decoy` | Merge | 1 | - | - | 0.1 | - | - | - | Verified with a condition: '/src/app/main.py is admitted' moves | 01 database a to reads |
| `01-bump-guard` | `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_bump_guard_aborts_when_a_parent_is_destroyed_mid_batch` | Merge | 1 | - | - | 0.1 | - | - | 2 | Verified | 01 database a to reads |
| `04-kernel-name` | `tests/base/test_mounts.py::test_add_mount_refuses_a_kernel_before_it_reads_a_name` | Thin | 2 | - | - | 0.1 | - | - | - | Verified | 04 base |
| `05-import-shapes` | `tests/test_native.py::TestPythonImports::test_the_kernel_matches_the_oracle_on_the_shapes` | Fold | 33 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 05 top level |
| `05-claims` | `tests/test_authority.py::test_invalid_principal_claims_return_one_classified_refusal` | Thin | 34 | - | - | 0.0 | - | - | 1 | Verified | 05 top level |
| `08-last-format` | `tests/kernel_store/test_store.py::test_the_format_moves_by_one_and_a_store_at_the_last_refuses` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: the earlier number is a second value of :316 | 08 smaller areas |
| `05-listing-seeds` | `tests/test_listing.py::test_beneath_and_governing_agree_with_a_scan_of_the_whole_table` | Fold | 39 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 05 top level |
| `07-loop-budget` | `tests/shell/test_host.py::test_a_budget_that_ends_a_line_is_its_failure` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: two checks move | 07 shell and programs |
| `04-closed-direct` | `tests/base/test_dispatch.py::test_closed_filesystem_fails_every_verb_as_backend_unavailable` | Merge | 16 | - | - | 0.0 | - | - | - | Verified with a condition: the verb the answer names moves | 04 base |
| `02-v35` | `tests/storage/database/test_versions.py::test_schema_refuses_v35_mount` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `02-defective-glob` | `tests/storage/database/test_search.py::TestRefusals::test_a_defective_glob_classifies_invalid` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `01-unlike-keys` | `tests/storage/database/test_bulk.py::TestBulkInsert::test_mixed_key_sets_are_refused` | Merge | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `08-hint-bound` | `tests/results/test_execution.py::test_a_cut_worked_out_with_each_not_saved_hint_holds_its_share` | Fold | 30 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 08 smaller areas |
| `06-older-revision` | `tests/mcp/test_reply.py::test_older_revision_matches_modern_text`, `test_older_revision_omits_structured_content` | Merge | 9 | - | - | 0.0 | - | - | - | Verified with a condition: two assertions on one reply | 06 mcp |
| `08-kinds-words` | `tests/results/test_facts.py::test_a_message_never_carries_a_path_however_the_fact_is_rebased` | Fold | 30 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 08 smaller areas |
| `02-trash-write` | `tests/storage/database/test_writes.py::TestTrashWritability::test_nothing_is_written_into_the_trash_view` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `01-profile-constants` | `tests/storage/database/test_dialects.py::TestDialectPolicy::test_the_folded_residual_is_declared_on_the_tuned_profiles_and_not_on_the_floor`, `test_the_tuned_profiles_are_sqlite_and_postgres_alone` and 16 more | Merge | 18 | - | - | 0.0 | - | - | - | Verified with a condition: one new test holds the 18 values as a table | 01 database a to reads |
| `07-errno` | `tests/programs/test_caller_files.py::test_each_kind_answers_its_errno` | Fold | 30 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 07 shell and programs |
| `06-no-annotations` | `tests/mcp/test_schemas.py::test_tool_annotations_omitted_on_unannotated_revision` | Thin | 22 | - | - | 0.0 | - | - | 1 | Verified | 06 mcp |
| `06-input-copy` | `tests/mcp/test_schemas.py::test_input_schema_returns_independent_copy` | Thin | 22 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `05-segments` | `tests/test_session_folders.py::test_every_segment_passes_the_rule_for_a_session_id` | Merge | 22 | - | - | 0.0 | - | - | - | Verified with a condition: one assertion joins the test at 169 | 05 top level |
| `01-one-session` | `tests/storage/database/test_reads.py::TestPatternFan::test_chunked_fan_serves_in_one_session` | Merge | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `08-bytes-bodies` | `tests/pattern_matching/test_matcher_parity.py::TestEngineParity::test_bytes_bodies_match_text_bodies_on_both_engines` | Fold | 23 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 08 smaller areas |
| `04-closed-router` | `tests/base/test_mounts.py::test_closed_router_answers_backend_unavailable_for_every_verb` | Remove | 7 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `02-uncapped` | `tests/storage/database/test_statistics.py::TestPlannerStatistics::test_the_step_runs_uncapped` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: two lines move | 02 database after reads |
| `06-budget-types` | `tests/mcp/test_budgets.py::test_wire_budgets_rejects_non_integer_field` | Thin | 20 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `04-detach-step` | `tests/base/test_mounts.py::test_detach_mount_step_rejects_missing`, `test_detach_mount_step_refuses_while_deeper_mounts_exist` | Merge | 2 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `05-turn-ids` | `tests/test_session_ids.py::test_a_turn_id_is_held_to_every_rule_of_a_session_id` | Thin | 21 | - | - | 0.0 | - | - | 1 | Verified | 05 top level |
| `01-pool-spellings` | `tests/storage/database/test_drivers.py::TestTheEngineArguments::test_an_in_memory_url_is_refused_a_pool_that_opens_a_second_connection` | Thin | 15 | - | - | 0.0 | - | - | 3 | Verified | 01 database a to reads |
| `05-mount-inverse` | `tests/test_paths.py::TestPathMount::test_roundtrip_with_then_without`, `test_roundtrip_without_then_with` | Merge | 16 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `04-backstop` | `tests/base/test_dispatch.py::test_funnel_backstop_answers_unsupported_when_capability_overclaims` | Merge | 1 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `06-every-reply` | `tests/mcp/test_reply.py::test_every_reply_passes_its_revisions_check` | Merge | 5 | - | - | 0.0 | - | - | - | Verified with a condition: one loop over both lists of answers | 06 mcp |
| `05-manifest` | `tests/test_skills.py::TestManifestHead::test_manifest_head_answers_none_for_each_malformed_text`, `test_a_credential_in_an_errors_data_stops_the_payload` | Merge | 2 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `05-lawful-id` | `tests/test_session_ids.py::test_a_lawful_id_comes_back_unchanged` | Merge | 12 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `08-other-rows` | `tests/results/test_render.py::TestRowsOfAnotherType::test_a_row_the_verb_does_not_answer_with_prints_its_path` | Fold | 13 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 08 smaller areas |
| `05-wasiverse-reader` | `tests/test_package.py::test_the_reading_of_wasiverses_uses_finds_each_shape` | Fold | 14 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 05 top level |
| `05-members` | `tests/test_authority.py::test_authority_from_attestation_rejects_invalid_members` | Thin | 12 | - | - | 0.0 | - | - | 2 | Verified with a condition: the two cases of a member with a space at an end stay: no case kept caught the check without its strip | 05 top level |
| `06-config-errors` | `tests/mcp/test_command.py::test_serve_http_config_errors_exit_config`, `test_serve_usage_errors_exit_usage` | Thin | 3 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `08-context-words` | `tests/lint/test_context_shape.py::test_intentions_have_their_sections`, `test_new_memos_label_their_claims` and 1 more | Remove | 3 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `05-folder-spelling` | `tests/test_session_folders.py::test_a_common_owner_id_is_its_own_segment`, `test_an_id_a_segment_cannot_hold_is_escaped_and_reads_back` and 3 more | Merge | 13 | - | - | 0.0 | - | - | - | Verified with a condition: any id absent from the table of 169 is added to it | 05 top level |
| `04-faces-take` | `tests/base/test_listing_cursor.py::test_every_face_takes_after_and_limit` | Fold | 11 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `07-adds-up` | `tests/shell/test_page_counts.py::test_the_counts_add_up` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 07 shell and programs |
| `08-format-45` | `tests/models/test_rows.py::TestBuildVFSTables::test_the_schema_format_is_45`, `test_the_family_ddl_compiles_on_postgres` | Merge | 2 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `01-bulk-mode` | `tests/storage/database/test_bulk.py::TestBulkInsertMode::test_a_profile_that_prefers_another_mode_keeps_it_on_any_driver` | Thin | 6 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `08-results-laws` | `tests/results/test_results.py::TestResultError::test_mount_rebase_round_trip`, `test_intersection_keeps_common_paths` and 7 more | Merge | 9 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `01-retries-spent` | `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_read_retry_exhaustion_classifies_conflict` | Merge | 1 | - | - | 0.0 | - | - | 2 | Verified with a condition: only :1176 goes; :1194 alone fails when first touch lets a spent retry escape, the fault it came with | 01 database a to reads |
| `01-autocommit` | `tests/storage/database/test_drivers.py::TestTheEngineArguments::test_autocommit_is_refused_on_every_dialect` | Thin | 8 | - | - | 0.0 | - | - | 3 | Verified | 01 database a to reads |
| `04-guard-bool` | `tests/base/test_session_guard.py::test_write_guard_is_a_bool` | Thin | 2 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `05-path-repeats` | `tests/test_paths.py::TestPath::test_no_infinite_recursion_on_construction`, `test_canonical_vfspath_verdicts` and 2 more | Thin | 9 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `04-places` | `tests/base/test_tool_places.py::test_a_count_of_places_that_is_no_whole_number_from_1_is_refused` | Thin | 5 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `05-scalar-kinds` | `tests/test_params.py::test_step_field_conversion_keeps_a_scalar_kinds_value` | Fold | 7 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 05 top level |
| `06-tightened` | `tests/mcp/test_line_tool.py::test_call_cli_forwards_tightened_deadline_limit` | Thin | 3 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `06-leeway` | `tests/mcp/test_auth.py::test_configured_leeway_forwarded_for_kid_mapping` | Thin | 4 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `08-ladder` | `tests/lint/test_code_shape.py::test_the_ladder_refuses_what_the_retired_rule_refused` | Fold | 7 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 08 smaller areas |
| `06-reply-repeats` | `tests/mcp/test_reply.py::test_exec_says_nothing_was_saved_in_its_warning`, `test_custom_text_budget_bounds_run_text` | Remove | 2 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `05-guard-children` | `tests/test_suite_guards.py::test_a_driver_thread_stopped_unawaited_ends_on_its_tests_loop`, `test_a_plain_transaction_that_reads_then_writes_fails_its_test` and 1 more | Fold | 3 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case; one child pytest serves the four | 05 top level |
| `05-absent-names` | `tests/test_params.py::test_the_version_preconditions_are_gone_from_every_face_and_the_table`, `test_params_py_writes_no_row` and 2 more | Remove | 4 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `01-unknown-dialect` | `tests/storage/database/test_dialects.py::TestDialectPolicy::test_a_dropped_engine_is_served_by_the_floor_under_its_own_name` | Merge | 4 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `04-mount-signatures` | `tests/base/test_mount_authority.py::test_every_mount_method_takes_an_authority` | Fold | 7 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `05-hops` | `tests/test_offload.py::TestOffloadedPerCall::test_hops_follow_the_call_total` | Thin | 2 | - | - | 0.0 | - | - | - | Verified | low, 05 top level |
| `08-standards-words` | `tests/lint/test_code_shape.py::test_the_standards_agree_with_the_tree`, `test_the_readme_says_neither_face_can_be_mounted_and_points_at_no_spec` | Remove | 2 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `04-merge-results` | `tests/base/test_dispatch.py::test_merge_of_nothing_is_empty`, `test_merge_preserves_distinct_but_equal_errors_from_different_mounts` and 1 more | Merge | 3 | - | - | 0.0 | - | - | 2 | Verified | low, 04 base |
| `01-vector-page` | `tests/storage/database/test_embed.py::TestEmbedDialectPaths::test_a_page_of_vectors_binds_one_vector_to_a_row` | Thin | 2 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `05-refused-batch` | `tests/test_manual_search.py::test_a_refused_batch_is_halved_and_a_text_refused_alone_is_skipped` | Thin | 2 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `05-docs-copies` | `tests/test_sync.py::test_the_management_allowlist_is_owned_by_ops`, `test_the_reference_page_is_in_the_nav` and 1 more | Remove | 3 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `01-probe-spelling` | `tests/storage/database/test_indexing.py::TestStatementLegality::test_pending_probe_is_row_presence_not_bare_exists` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `05-tmp-refusal` | `tests/test_session_folders.py::test_a_refusal_beneath_tmp_names_the_callers_folder` | Thin | 3 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `08-empty-renders` | `tests/results/test_render.py::TestGrepRendering::test_empty_region_text_without_fallback_renders_empty_lines`, `test_an_empty_graph_says_no_rows` and 1 more | Merge | 3 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `01-refused-build` | `tests/storage/database/test_drivers.py::TestAStorageRefusedAnArgument::test_is_refused_when_it_is_built_and_opens_no_connection` | Thin | 3 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `08-vector-repeats` | `tests/models/test_vector_native.py::TestColumnTypes::test_the_native_dialects_and_their_types`, `test_each_dialect_binds_its_own_form` and 1 more | Merge | 3 | - | - | 0.0 | - | - | - | Verified with a condition: the dialect set moves | 08 smaller areas |
| `06-empty-page` | `tests/mcp_servers/test_walk.py::test_a_page_that_adds_nothing_rejects_the_walk` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: the empty second page joins the loop | 06 mcp |
| `04-merge-fanout` | `tests/base/test_dispatch.py::test_merge_fanout_pinned_failure_stays_fatal`, `test_merge_fanout_unpinned_failure_demotes_beside_live_branches` and 2 more | Merge | 4 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `06-kind-tables` | `tests/mcp/test_schemas.py::test_kind_schema_table_covers_every_param_kind`, `test_kind_parser_table_covers_every_param_kind` | Remove | 2 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `01-creator-isolation` | `tests/storage/database/test_drivers.py::TestTheEngineArguments::test_a_creator_is_refused_on_every_dialect`, `test_any_other_isolation_level_passes_through` | Thin | 4 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `04-kernel-reach` | `tests/base/test_kernel_store.py::test_a_session_cannot_reach_the_kernel_store` | Remove | 2 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `05-ops-gone` | `tests/test_ops.py::test_cli_and_rm_are_not_ops`, `test_run_is_gone_from_every_face_and_table` and 1 more | Remove | 3 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `03-python-shapes` | `tests/storage/test_protocol.py::test_transport_error_is_an_exception_subclass`, `test_transport_error_raises_and_carries_a_message` and 1 more | Remove | 3 | - | - | 0.0 | - | - | - | Verified | 03 conformance |
| `02-trash-days` | `tests/storage/database/test_trash.py::TestDestroy::test_negative_trash_days_refuses_at_construction` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `08-gram-repeats` | `tests/models/test_code_grams.py::TestPlannerStructure::test_over_cap_character_classes_split_the_run`, `test_groups_are_adjacency_transparent` and 1 more | Merge | 3 | - | - | 0.0 | - | - | - | Verified with a condition: one `assert_no_false_negative` line moves | 08 smaller areas |
| `08-dropped-fields` | `tests/models/test_signals_kernel.py::TestParity::test_the_oracle_refuses_what_the_engine_refuses`, `test_metadata_fields_left_the_model` and 1 more | Remove | 3 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `01-imports-downward` | `tests/storage/database/test_pages.py::test_the_module_imports_downward` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `02-wall-positive` | `tests/storage/database/test_search.py::TestRefusals::test_the_wall_budget_must_be_positive` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `01-engine-setter` | `tests/storage/database/test_core.py::TestTheHost::test_the_engine_cannot_be_replaced` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | low, 01 database a to reads |
| `01-host-is-core` | `tests/storage/database/test_core.py::TestTheHost::test_the_engine_host_is_an_engine_core` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `04-new-kinds` | `tests/base/test_gates.py::test_exception_for_kind_new_kinds_fall_back_to_base` | Merge | 3 | - | - | 0.0 | - | - | - | Verified with a condition: the three kinds are listed in :55 | 04 base |
| `04-posture-signatures` | `tests/base/test_mount_posture.py::test_add_mount_takes_a_posture_that_defaults_to_none`, `test_update_mount_and_the_mount_take_no_posture` | Fold | 2 | - | - | 0.0 | - | - | - | Verified with a condition: one test loops over every case | 04 base |
| `05-reserved-kind` | `tests/test_authority.py::test_a_reserved_kind_never_yields_a_system_or_anonymous_actor`, `test_the_token_door_is_named_with_the_doors` | Merge | 2 | - | - | 0.0 | - | - | - | Verified | 05 top level |
| `04-closed-grants` | `tests/base/test_grant_routing.py::test_a_closed_filesystem_refuses_grants` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `01-expire-on-commit` | `tests/storage/database/test_core.py::TestTheHost::test_a_session_keeps_its_rows_after_a_commit` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `08-hash-pin` | `tests/ranking/test_embedders.py::test_the_hashing_embedder_is_pinned` | Merge | 1 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `08-answer-table` | `tests/results/test_rows.py::test_the_table_names_the_row_of_every_verb_of_rows`, `test_a_write_renders_the_status_of_its_changes` | Merge | 2 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `05-table-signatures` | `tests/test_params.py::test_every_verb_signature_matches_the_table`, `test_the_traverse_signature_defaults_equal_the_table_defaults` | Merge | 2 | - | - | 0.0 | - | - | - | Verified with a condition: defaults not in test_steps.py:167 move there | 05 top level |
| `01-and-composes` | `tests/storage/database/test_membership.py::TestMembership::test_the_predicate_composes_with_other_where_terms` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `08-model-repeats` | `tests/models/test_models.py::TestRowMirrors::test_non_entry_mirrors_resolve_to_version_and_edge`, `test_notebooks_split_by_cell_source` | Merge | 2 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `02-seam-unset` | `tests/storage/database/test_topology.py::TestSeams::test_a_seam_with_no_handler_is_a_no_op` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `02-weight` | `tests/storage/database/test_rights.py::test_weight_counts_the_pieces_a_view_will_hold` | Merge | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `08-two-constants` | `tests/kernel_store/test_store.py::test_the_package_exports_the_constants_of_the_interface` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `04-recorder` | `tests/base/test_dispatch.py::test_the_recorder_answers_admits` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `08-skills` | `tests/lint/test_code_shape.py::test_the_review_skills_write_review_files` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: the skill's output folder moves | 08 smaller areas |
| `04-verb-noun` | `tests/base/test_mount_admin.py::test_the_mount_methods_are_a_verb_then_the_noun` | Remove | 2 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `02-revive` | `tests/storage/database/test_writes.py::test_a_staged_entry_carries_no_revive` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `02-pin-borrow` | `tests/storage/database/test_topology.py::TestTopologyOptions::test_topology_pin_never_borrows_the_op_pin` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: one line moves | 02 database after reads |
| `01-format-version` | `tests/storage/database/test_lexical.py::TestFingerprint::test_the_declared_format_version` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `04-doubles` | `tests/base/test_chmod.py::test_the_doubles_are_mutating_storages_without_the_mode_family` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | low, 04 base |
| `08-old-docs` | `tests/scripts/test_docs_site.py::test_mkdocs_no_longer_builds_the_new_pages` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `08-one-name` | `tests/embedding/test_spec.py::test_embedder_from_spec_reexported_at_package_root` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `08-old-paths` | `tests/results/test_results.py::test_reexported_error_objects_keep_their_identity` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 08 smaller areas |
| `02-meta-chain` | `tests/storage/database/test_segments.py::TestPathSegments::test_trash_paths_carry_the_meta_chain` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 02 database after reads |
| `01-declared-budgets` | `tests/storage/database/test_lexical.py::TestBatchBudgets::test_the_declared_budgets` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: an upper bound on each budget joins test_indexing.py:2052 | 01 database a to reads |
| `06-annotations-read` | `tests/mcp/test_reply.py::test_every_function_that_takes_a_revision_takes_a_revision_type` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `08-verb-for` | `tests/results/test_render.py::TestActionRendering::test_verb_for_write_and_unmapped_fallback` | Remove | 1 | - | - | 0.0 | - | - | - | Verified with a condition: with the branches it reaches | 08 smaller areas |
| `04-exit-hop` | `tests/base/test_dispatch.py::test_exit_hop_accepts_none` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 04 base |
| `01-sqlstate` | `tests/storage/database/test_dialects.py::TestDialectPolicy::test_pyodbc_style_sqlstate_in_args_classifies` | Merge | 1 | - | - | 0.0 | - | - | - | Verified | 01 database a to reads |
| `06-manual` | `tests/mcp_servers/test_manual.py::test_a_manual_reads_to_the_byte` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: both tests' assertions stay | 06 mcp |
| `06-frozenset` | `tests/mcp/test_serve.py::test_validate_tools_normalizes_collection_to_frozenset` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `06-non-loopback` | `tests/mcp/test_serve.py::test_security_settings_disabled_for_non_loopback_host` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `06-unsent` | `tests/mcp_servers/test_owner.py::test_an_unsent_outcome_is_neither_claimed_nor_settled` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `02-seam-clear` | `tests/storage/database/test_topology.py::TestSeams::test_clearing_an_absent_seam_is_fine` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: a second `clear` | 02 database after reads |
| `08-call-table` | `tests/models/test_kernel_rows.py::test_the_call_table_holds_the_two_columns_and_the_session_index` | Merge | 1 | - | - | 0.0 | - | - | - | Verified with a condition: the partial-index clause moves | 08 smaller areas |
| `04-two-kinds` | `tests/base/test_authority.py::test_unauthenticated_is_its_own_kind_beside_permission_denied` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | low, 04 base |
| `06-request-auth` | `tests/mcp/test_serve.py::test_request_auth_reads_the_requests_own_authority` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 06 mcp |
| `03-same-bases` | `tests/storage/test_conformance.py::test_the_psycopg_leg_runs_every_contract_the_asyncpg_leg_runs` | Remove | 1 | - | - | 0.0 | - | - | - | Verified | 03 conformance |

## 5. What was refuted or left

| Row | Tests | Verdict | SQLite ids | Postgres ids | psycopg ids | Python leg, s | Postgres leg, s | psycopg leg, s | Faults tried | Status | Reading |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `04-copy-proof` | `tests/base/test_policies.py::test_a_cross_mount_copy_proof_issues_the_same_statements_at_ten_and_ten_thousand_pairs` | Merge | 1 | - | - | 16.9 | - | - | 2 | Refuted: a judgement asked again for every 2,000 pairs is seen by this test alone; one guarded run at 10,000 beside the one at 10 keeps that for about half the time | 04 base |
| `02-anonymous-24` | `tests/storage/database/test_rights.py::TestPostureGate::test_a_scoped_anonymous_call_leaks_nothing_under_either_posture_order` | Thin | 6 | - | - | 11.2 | - | - | - | Not checked: the seconds are one shared fixture's, so nothing is saved, and the nine cases are not named | unsure, 02 database after reads |
| `01p-commit-model` | `tests/storage/database/test_atomicity.py::test_a_method_commits_as_its_model_says_on_postgres` | Thin | - | 12 | - | - | 3.1 | - | - | Not checked: no fault was put in on a server | 01 database a to reads |
| `02p-replays` | `tests/storage/database/test_replays.py::test_a_record_of_the_old_format_is_refused_and_changes_nothing`, `test_a_claim_that_fails_otherwise_is_not_answered_as_a_running_send` | Thin | - | 3 | 3 | - | 0.6 | 0.7 | - | Not checked: no fault was put in on a server | 02 database after reads |
| `01p-redrives` | `tests/storage/database/test_races.py::TestGenerationConsistency::test_a_refresh_redrives_a_search_as_decision_30_counts` | Merge | - | 3 | - | - | 1.3 | - | - | Not checked: no fault was put in on a server | 01 database a to reads |
| `01p-gram` | `tests/storage/database/test_grep.py::test_a_letter_pair_the_matcher_equates_is_found_through_the_index`, `test_a_pattern_the_two_parsers_read_apart_is_found_through_the_index` | Remove | - | 2 | - | - | 0.8 | - | - | Not checked: no fault was put in on a server | 01 database a to reads |
| `02p-changes` | `tests/storage/database/test_session_changes.py::test_an_ending_on_a_mount_that_is_not_ready_answers_every_life_after_one_first_touch`, `test_a_mount_that_cannot_be_read_answers_its_fact_in_place_of_a_page` and 2 more | Remove | - | 4 | - | - | 0.6 | - | - | Not checked: no fault was put in on a server | 02 database after reads |
| `08-uncached` | `tests/ranking/test_harness.py::TestBaseline::test_bm25_holds_the_gate_on_beir`, `test_search_equals_the_bm25_baseline_on_beir` and 3 more | Remove | 7 | - | - | 0.4 | - | - | - | Not checked: they skip where the corpora are absent and cost nothing | unsure, 08 smaller areas |
| `02p-holds-none` | `tests/storage/database/test_rights.py::test_holds_at_none_reads_nothing` | Remove | - | 1 | 1 | - | 0.2 | 0.2 | - | Not checked: no fault was put in on a server | 02 database after reads |
| `01p-absent-fields` | `tests/storage/database/test_caller_rights.py::test_a_call_that_does_not_name_the_fields_has_neither` | Remove | - | 1 | - | - | 0.3 | - | - | Not checked: no fault was put in on a server | 01 database a to reads |
| `06-inverse` | `tests/mcp/test_inverse.py`, `tests/mcp/test_inverse_hostile.py` | Remove | 129 | - | - | 0.3 | - | - | - | Not checked: waits on whether `mcp/testing.py` stays | unsure, 06 mcp |
| `02p-metadata-row` | `tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear` | Remove | - | 1 | - | - | 0.3 | - | - | Not checked: no fault was put in on a server | 02 database after reads |
| `01p-signature-none` | `tests/storage/database/test_fresh.py::TestGrepReadsOnlyWhatASignatureAdmits::test_a_word_no_pending_file_holds_reads_no_body` | Merge | - | 1 | - | - | 0.2 | - | - | Not checked: no fault was put in on a server | 01 database a to reads |
| `01p-trait` | `tests/storage/database/test_engine.py::TestConstruction::test_the_tuned_profiles_keep_answers_from_construction_and_the_floor_does_not` | Remove | - | 1 | - | - | 0.0 | - | - | Not checked: no fault was put in on a server | 01 database a to reads |
| `06-non-wire` | `tests/mcp/test_schemas.py::test_kind_schema_refuses_non_wire_kind`, `test_parse_param_refuses_non_wire_kind` | Remove | 4 | - | - | 0.0 | - | - | - | Refuted: four checks in `mcp/schemas.py` lose their cover unless they go too, a change of `src/` | 06 mcp |
| `03-old-names` | `tests/storage/test_protocol.py::test_the_old_family_names_are_gone`, `test_the_old_index_names_are_gone` | Remove | 2 | - | - | 0.0 | - | - | 1 | Refuted: the first is the only killer of ledger row N3 | unsure, 03 conformance |
| `01-redrive-mode` | `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_classifier_redrive_mode_raises_for_any_miss` | Merge | 1 | - | - | 0.0 | - | - | 1 | Refuted: the test cited reaches another branch; `writes.py:1112` loses its cover and the fault it came with goes unseen | 01 database a to reads |
| `06-admits-cli` | `tests/mcp/test_serve.py::test_admits_cli_returns_false_for_verbs_selection` | Remove | 1 | - | - | 0.0 | - | - | - | Refuted: `mcp/serve.py:731` loses its cover until an HTTP test exists | 06 mcp |

Five rows hold in a smaller form than their reading gave, and stand in the table above with it: `02-traverse-seeds`, `05-members`, `06-main-module`, `01-retries-spent` and `06-server-down`. `06-hints` needs one verb kept on every revision.

- **The traverse seeds.** The fifteen seeds of the reading miss three faults: a low point compared with the wrong sign, a back edge left out, and the wrong leaf removed first. Seeds 13, 28 and 39 beside the fifteen catch all three.
- **The copy proof.** A judgement asked again for every 100 pairs is caught by the test that stays. One asked again for every 2,000 is not, since that test stops at 1,000.
- **The redrive mode.** The test cited as staying reaches `writes.py:1062`. The one to be merged is the only one to reach `:1112`.

## 6. Keep, and cheaper

These tests stay, and a reading saw a cheaper way to say the same. The seconds are today's cost on the Python leg, not the saving. Together they are 914 s. No cheaper form was tried here. The cheaper-tests study tried the ones marked with a patch, and their saving is in the "cheaper tests" columns of section 2 and nowhere else. `01-judgements` overlaps patch 1 as well: with that patch on, it saves nothing more.

| What | Tests | Ids | Python leg today, s | The cheaper form | Covered by a trial patch of the cheaper-tests study | Reading |
|---|---|---|---|---|---|---|
| A step fed a list is one call | `tests/shell/test_programs.py::test_a_step_with_a_list_is_one_call_of_its_verb` | 7 | 199.5 | one batched write of the 2,000 files | Patch 1 | 07 |
| Served `grep` and `find` lines | `tests/shell/test_programs.py::test_a_served_grep_prints_what_the_library_prints_at_one_grep_call` and 2 more | 139 | 111.9 | one world for both runs of a line; the seeds in one batch are in patch 1 | Patch 1, the seeds | 07 |
| 300 patterns over 3,000 files | `tests/storage/database/test_fresh.py::TestTheTestInTheStatement::test_the_rows_change_no_answer` | 1 | 44.2 | 300 files, or the matcher and the signature with no store | No; the study kept it whole | 01 |
| Waits behind a held writer | `tests/kernel_store/test_store.py::test_a_mount_read_returns_while_the_store_writer_is_held` and 1 more | 2 | 41.6 | the shipped bound of one second | Patch 6 | 05 and 08 |
| Ten thousand tools | `tests/base/test_tools.py::test_ten_thousand_tools_rights_and_page_counts` | 1 | 40.6 | 2,000 tools, limits cut in proportion | No | 04 |
| A count before a scan | `tests/shell/test_search_bounds.py::test_a_count_fetches_the_same_rows_whatever_the_tree_holds` | 5 | 34.8 | one batched write | No | 07 |
| Statements grow by chunk | `tests/shell/test_engines.py::test_a_statement_count_grows_with_the_chunks_of_the_list` | 5 | 34.5 | one world an engine for the five lines | No | 07 |
| Two writers cross the threshold; a second crossing | `tests/storage/database/test_statistics.py::TestPlannerStatistics::test_two_writers_crossing_together_analyze_once` and 1 more | 2 | 30.0 | tens of files, then ten times as many | No | 02 |
| The scope channel, grep and search | `tests/storage/test_conformance.py::TestSqliteConformance::test_scope_channel_greps_as_composition` and 1 more | 4 | 27.8 | 67 of the 163 cases; glob keeps them all | No | 03 |
| Ranking quality | `tests/ranking/test_harness.py::TestBaseline::test_search_equals_the_bm25_baseline_on_vfs_native` and 4 more | 5 | 25.3 | one loaded corpus and one keyword run a module | No | 08 |
| No statement grows with the dirty set | `tests/storage/database/test_refresh.py::TestBounds::test_no_statement_grows_with_the_dirty_set_or_the_live_set` | 1 | 23.6 | 1,000 files and the parameter budget cut by the same factor | No; the study kept it whole | 02 |
| Ten thousand seeds of a walk | `tests/storage/database/test_traverse.py::TestStatements::test_ten_thousand_seeds_issue_the_declared_statement_count` | 2 | 23.0 | both budgets asked of one store | No | 02 |
| `history_fs`, the three paging tests that stay | `tests/mcp/test_reply.py::test_a_versions_batch_of_three_files_pages_every_version_once_wherever_the_cut_falls` | 6 | 23.0 | one history a module; the figure is the third test alone, the thinned rows hold the rest | Patch 1, in batches | 06 |
| A hang fails alone; a swallowed deadline | `tests/test_suite_guards.py::test_a_hung_test_fails_alone_and_leaves_every_stack_in_a_file` and 1 more | 2 | 22.4 | a deadline of one second | No | 05 |
| The start check of every tool | `tests/mcp/test_serve.py::test_the_check_asks_one_rungs_at_for_every_tool` | 1 | 20.8 | 200 tools | No | 06 |
| Both prefilters answer alike | `tests/base/test_glob_namespace.py::test_both_prefilters_answer_alike` | 13 | 17.2 | smaller worlds | No | 04 |
| The proof of a copy across mounts | `tests/base/test_policies.py::test_a_cross_mount_copy_proof_issues_the_same_statements_at_ten_and_ten_thousand_pairs` | 1 | 16.9 | one guarded run at 10,000 beside the one at 10, in place of four runs | No | 04 |
| A rewind of 10,000 files | `tests/base/test_session_rewind_files.py::test_a_rewind_of_10000_written_files_sends_a_bounded_number_of_statements` | 1 | 14.7 | 2,000 files | No | 04 |
| Ten thousand patterns | `tests/storage/test_conformance.py::TestSqliteConformance::test_a_page_of_ten_thousand_patterns_builds_each_chunk_once_a_fetch` | 1 | 14.4 | the key written down, not learnt from a first page | No | 03 |
| Every answer survives storage | `tests/storage/database/test_replays.py::test_the_codec_keeps_every_answer_equal` and 1 more | 2 | 12.7 | the lawful answers built once a module | No | 02 |
| A key for every row | `tests/storage/database/test_writes.py::TestRequiredVid::test_a_key_for_every_row_adds_no_statement` | 2 | 11.4 | 2,500 files | No | 02 |
| Ten thousand ranged paths | `tests/storage/database/test_ranged_reads.py::test_ten_thousand_ranged_paths_keep_the_membership_budget` | 1 | 10.4 | 1,000 binary files in place of 10,000 | No | 01 |
| Appends keep their tails | `tests/storage/database/test_versions.py::test_appends_keep_their_tails` | 1 | 10.1 | 25 appends a file | No | 02 |
| The destination probe | `tests/storage/database/test_authorized.py::TestCost::test_the_destination_probe_seeks_each_piece_and_never_passes_over_the_source` | 1 | 10.0 | 1,000 and 2,000 rows | No | 01 |
| Fresh rows in bounded executions | `tests/storage/database/test_fresh.py::TestWhatAWriteSends::test_a_batch_writes_its_rows_in_bounded_executions` | 1 | 9.7 | 1,000 and 2,000 files with the row constant at 100 | No | 01 |
| An edit past the body bound | `tests/programs/test_door.py::test_an_edit_past_the_body_bound_is_refused` | 1 | 9.2 | 4,096 replacements of 1,024 characters | No | 07 |
| Two hundred files | `tests/shell/test_programs.py::test_a_recursive_grep_over_two_hundred_files_is_one_grep_call` and 1 more | 2 | 8.7 | one batched write | No | 07 |
| A caller of many grants | `tests/storage/database/test_grep.py::TestPushdownBindAccounting::test_a_caller_of_many_grants_packs_within_the_depth_budget` | 1 | 8.4 | the grants stored in one transaction | No | 01 |
| A hidden tool among the words | `tests/test_bin_words.py::test_a_hidden_tool_leaves_no_trace_among_the_words` | 1 | 8.2 | two kernels in all | No | 05 |
| A wide scoped glob | `tests/base/test_glob_namespace.py::test_a_wide_scoped_glob_builds_roots_plus_arms` | 1 | 7.5 | 1,000 roots | No | 04 |
| The facade on a batch of 10,000 | `tests/test_sync.py::test_a_ten_thousand_entry_write_costs_what_the_async_path_costs` | 1 | 6.6 | 500 entries | No | 05 |
| Ten thousand files copied across mounts | `tests/base/test_copy_across_mounts_at_scale.py::test_ten_thousand_files_copy_across_mounts_bounded_and_offloaded` | 1 | 6.5 | a lower page size and fewer files | No | 04 |
| A paged and a cut listing | `tests/storage/database/test_listing_bounds.py::test_a_batch_listing_read_in_several_pages_is_the_listing_read_whole` and 6 more | 17 | 6.5 | one world a module | No | 01 |
| The facade's shared guard | `tests/test_sync.py::test_a_management_call_from_the_loop_thread_raises` and 4 more | 110 | 6.2 | one closed facade a module | No | 05 |
| Relative paths in a batch | `tests/base/test_tools.py::test_a_batch_of_relative_paths_costs_what_absolute_ones_cost` | 1 | 6.2 | 1,000 entries | No | 04 |
| A long history over HTTP | `tests/mcp/test_tools.py::test_versions_tool_pages_a_long_history_with_every_version_once` | 1 | 4.9 | a shorter history under a lower ceiling | No | 06 |
| Pages over two mounts | `tests/base/test_listing_cursor.py::test_a_glob_over_two_mounts_drains_in_three_pages` and 1 more | 2 | 2.6 | 30 files and pages of 10 | No | 04 |
| Expiry in chunks | `tests/test_call_log_lifetime.py::test_no_subject_row_stands_without_its_call_between_two_chunks` and 1 more | 2 | 1.1 | the chunk constant patched | No | 05 |
| A worker's death; a garbled answer | `tests/test_grammar.py::test_many_lanes_name_every_culprit` and 1 more | 15 | 0.6 | the parser called for thirteen of the cases | No | 05 |
| A page of a session's changes | `tests/storage/database/test_session_changes.py::test_the_read_is_one_statement_whatever_the_life_holds` | 1 | 0.5 | 1,000 rows | No | 02 |

## 7. Gaps the readings and the trials found

Behaviour that no test holds, the ones worth filling first at the top.

- **A shell line that must create a file accepts one that exists.** With `create_new` ignored (`src/vfs/shell/host.py`) every test of `tests/shell` passes.
- **The hole arm of the visible set under a scope.** With its scope dropped (`ranges.py`, `holed_arms`) every rights and listing test on SQLite passes.
- **`tools="verbs"` closing `cli` over HTTP.** Only a private helper is asserted (`tests/mcp/test_serve.py:1548`).
- **How long a read may wait beside a held writer**, in tries or statements: the exception described above has no test.
- **The random graph comparison as a caller with partial rights** (`test_traverse.py:400`).
- **A stale posting after a restore to a new path** (`trash.py:1200`).
- **`cp`, `mv` and `chmod` on the vfs host in the program cases, and `cp` and `mv` onto an occupied target on a server engine.**
- **Every keyword of every synchronous verb reaching the router** (`src/vfs/sync.py`), and `after` and `limit` through the synchronous face.
- **Signature admission paired with the matcher below the storage layer.** That is why one test of 44 s carries the whole law.
- **First touch opening its connection with the topology options** (`engine.py:692`); `test_engine.py:414` has the name and not the check.
- **`target_seek`, `folded_residual` and `vector_distance` on Postgres** are found only as declared values.
- **A psycopg connection lost** before a commit or inside a statement; it is staged on asyncpg alone (`test_commits.py:302`, `:373`).
- **The parent's version raised on a deleted row** (`writes.py`): the liveness term can go with every test green.
- **A newline in a fixed string refused by the shipped matcher**; only the oracle is asked.
- **A stored `/.vfs` row under a pattern with an exclusion**, which `test_glob_namespace.py:370` claims and does not stage.
- **That the in-memory storage sends the SQL the file storage sends.** One test that compares the statements of a few verbs would hold the premise of `03-memory`.

Tests that pass while checking less than they say:

- `tests/mcp/test_reply.py:1114` asserts under `if len(rows) == 2`.
- `tests/base/test_trash_view.py:768` asserts with `all(...)` over errors that may be none.
- `tests/shell/test_programs.py:839` asserts that a list nothing fills is empty.
- `tests/mcp/test_command.py`, `test_run_serve_async_handles_unsupported_sigterm`, ends on an assertion that is always true.
- `tests/storage/database/test_segments.py:239` does not check that its verbs succeed, and `test_rights.py:3267` and `:3326` check success and not the answer.
- `tests/storage/database/test_grep.py:1542` looks for ` OR ` in a statement that one arm already satisfies.
- `tests/shell/test_host.py:1186` accepts either of two refusals that say different things about a hidden path.
- `tests/storage/database/test_races.py:387` means to try two isolation levels and tries one.
- `tests/support/integrity_contract.py:1269` skips the rival writes in memory without saying so.
- `tests/mcp/test_schemas.py:479` and `:611` to `:740` check that a call is refused or succeeds, not why or with what.

### Stale rows of the mutant ledger

None is caused by the set. `context/standards/mutant-ledger.md` names killers that no longer exist, at least in P7, P11, P14, P15, P18, P19, L11, N9, K4 to K7, K9 to K12, S5, A3, A4, A6, A7, A9, A10, A12 to A15, A18, D28, D29, H10, H14, T43 and T51. P12 names a function that is no longer in `src/vfs`. The change D25 describes no longer makes any test fail.

## 8. Not checked

- **The assertions that must move.** No trial wrote the merged or looped form of a test, so a condition is a reading's word for what has to be added.
- **The rows tried by coverage alone**, 148 verified and 76 conditional on the Python leg. A test can cover a line and not notice what it does.
- **The two largest merges.** `01-judgements` and `04-write-formula` put the same assertions into fewer tests, so no fault was tried for them.
- **The Postgres rows marked "Not checked" in section 5.** No fault was put in on a server for them. Each has the same test on SQLite, which stays.
- **Postgres 15 to 18.** Only 19 was run. Whether a plan differs by version on the rows that go was not asked.
- **The other Python versions.** Coverage is asked of 3.13 alone, as in CI.
- **CI itself.** The steps in section 2 are scaled from this machine, where four workers ran against two in CI.
- **The rows of unsure verdict** left in section 5: the round trips of `mcp/testing.py`, the corpora that no job downloads, and the nine anonymous cases that no reading names.
- **Combinations of faults.** Each was tried alone.
