# tests/shell and tests/programs: which tests earn their place

Seconds come from `files.tsv`, `fixtures.tsv` and `top-tests.tsv` under `agents/2026-12-25-a-pull-requests-tests-finish-in-five-minutes/spikes/01/results/`. A figure marked INFERRED is an estimate from those figures and the code, never a measurement. Everything else was READ at the line named. No test was run, no mutant was made and no coverage was measured.

## Summary

- Tests collected in the area: 2,186 (1,556 in `tests/shell/`, 630 in `tests/programs/`). Files read: 42 test files, plus `tests/programs/conftest.py`, `tests/support/programs.py` and `tests/support/caller_files.py`. About 20,000 lines.
- Counts by verdict, in collected ids:

| Verdict | Ids it covers | Ids no longer collected if acted on | Seconds |
|---|---|---|---|
| Keep | 1,520 | 0 | not known by test |
| Keep, cheaper | 159 | 0 | 277.3 measured on 11 ids, of which about 225 can go from 8 of them (INFERRED); the served lines, the row counts and the 200-file tests save about 80 more (INFERRED) |
| Thin the parameters | 420 | about 284 | 40 to 60 saved (INFERRED) |
| Merge | 80 | 73 | about 7 saved in one fixture (INFERRED from 17.20 s over 60 set-ups); the rest not known |
| Remove | 2 | 2 | not known |
| Unsure | 5 | 0 | not known |

- One test of seven parameters costs 230.7 s, 44% of the second costliest file, because each parameter writes 2,000 files one call at a time to prove which verbs one line calls.
- The rest of the cost of `tests/shell/test_programs.py` is world building: about 21 single writes a world, usually two worlds a test. The assertions are cheap and mostly worth keeping.
- Few tests here are worthless. The area is expensive in its set-up and repetitive in three tables: the language sample, the non-recursive `grep` cases, and one table run on two names for one engine.

## Verdicts other than Keep

| Tests (path::name or pattern) | Collected | Seconds | Verdict | What it pins | What else pins it, or why nothing depends on it | Lost if acted on | Check owed | Confidence |
|---|---|---|---|---|---|---|---|---|
| `tests/shell/test_host.py::test_a_language_case_runs_on_the_vfs_host_as_on_the_reference_host` | 289, to about 89 | about 30 to 45 of the file's 113.46 (INFERRED) | Thin the parameters | One bash case in ten of the language tier answers the same on the vfs host | `crates/vfs-shell/tests/corpus.rs` runs every case on the Rust reference host in CI (`.github/workflows/test.yml:110`). By a text scan of the scripts, 57 of the 289 touch a file, a directory or a glob; the other 232 (arithmetic, quoting, `printf`, `for`, `case`, `declare`) ask the vfs host for nothing it answers from a file system. Keep the 57 and one case for each remaining category | A fault that only the WebAssembly build has, such as a 32-bit integer width, in a construct no kept case uses. `crates/vfs-shell-wasm/tests/module_laws.rs` holds fuel, slices and memory, not the language. A decision of 2026-12-09 kept the sample as it is (`agents/2026-12-06-the-shell-pages-corpus-counts-match-the-corpus/spec.md`, decision 2), so this row reopens it | none for `src/vfs`; the scan is approximate and each dropped case should be looked at | medium |
| `tests/shell/test_programs.py::test_a_grep_or_find_case_runs_on_the_vfs_host_as_bash_recorded_it[programs/grep/*]`, the 52 with no recursive flag | 57, to about 10 | about 15 (INFERRED) | Thin the parameters | `grep` over named files and standard input prints what GNU grep prints | A `grep` with no `-r` is handed back to the shell's own library (`tests/shell/test_search_plan.py:110`), the code `corpus.rs` runs over the same cases. The 5 recursive cases and all 39 `find` cases reach vfs's own code and stay. Keep about 5 of the 52: a named file, a missing file, standard input, a directory, a count | A host read answered wrongly for one odd body, which `test_host.py` holds in its own read tests. Decision 2 above covers this set too | none | medium |
| `tests/shell/test_occupied_targets.py`, all ten functions | 74, to 37 | not known | Thin the parameters | `cp` and `mv` onto an occupied target | `ENGINES` is `memory` and `sqlite` (`:35`). `InMemoryStorage` is a construction-only subclass of `SQLiteStorage`, with every verb from `DatabaseStorage` (`src/vfs/storage/backends/memory.py:41-48`). The SQL is the same, and each line runs alone, so the connection pool is not in play. Drop one; the better second engine is Postgres, see Gaps | Nothing found | none | high |
| `tests/programs/test_caller_files.py::test_each_kind_answers_its_errno` | 31, to 1 | near none | Merge | The errno of each error kind | The whole table can be one comparison beside `test_every_error_kind_is_in_the_errno_table` (`:562`), which already holds that each kind is present | Nothing; a failure would name the pair in the comparison and not in the id | none | high |
| `tests/programs/test_javascript_runs.py::test_one_stored_file_imports_another` (10), `test_how_a_run_ends` (8), `test_a_write_takes_no_flag` (5), `test_a_package_is_never_found` (4), `test_a_program_reads_its_input_whole` (3) | 30, to 5 | about 7 saved (INFERRED: 25 fewer set-ups at 0.29 s) | Merge | What `js` imports, how it ends, and what it ignores | Each parameter builds a new world (`:50`) to run one small program. No case changes what the next reads once it has a folder of its own | Nothing; a loop names the failing case in its message | none | high |
| `tests/programs/test_word_runs.py::test_each_word_of_utils_runs_over_a_relative_name` | 15, to 1 | not known | Merge | Each word of `utils` runs, exits and prints over a relative name | All 15 are one WebAssembly program and the same vfs path; the fixture (`:48`) builds four files each time. No word of the table changes a file that another reads | Nothing | none | high |
| `tests/shell/test_host.py::test_a_command_never_runs_before_its_refused_redirection` | 1 | not known | Merge | A `{ rm; echo; }` group does not run when its redirection is refused | `test_a_refused_redirection_leaves_its_command_undone` (`:222-244`) builds the same grants and holds the same rule. Add the line as a sixth parameter with its check that the file still stands | Nothing, if the line moves; the group with a host-side effect is held nowhere else | none | high |
| `tests/shell/test_host.py::test_a_budget_that_ends_a_line_is_its_failure` (`:653`) | 1 | not known | Merge | A loop budget ends a line with 137 | `tests/shell/test_refusal_words.py:136` runs the same line with the same limit and also checks the message and the data. Move `success is False` and the kind there | Nothing, if the two checks move | none | high |
| `tests/shell/test_programs.py`, the parameter `trav outbound /g/a.md` (`:574`) | 1 | not known | Merge | `trav` is `traverse` | `tests/shell/test_refusal_words.py:463` runs the same words, compares them with `traverse`, and checks the authority too | Nothing | none | high |
| `tests/shell/test_search_bounds.py::test_a_cut_short_grep_prints_its_rows_says_so_once_and_exits_2` (`:99`) | 1 | not known | Merge | A `grep -r` cut short prints its rows, one line on standard error, and exits 2 | `tests/shell/test_programs.py:823` holds the same for three lines. Give that table a `-rl` line and compare its whole message | The exact message, if it is not carried over | none | medium |
| `tests/programs/test_limit_runs.py::test_pandas_reads_a_csv_within_the_default_budget` (`:159`) | 1 | not known; one start of Python with no saved image | Remove | pandas reads 100,000 rows inside the default budget | `tests/programs/test_python_runs.py:109` makes the same file, reads it with the same call and expects the same two numbers, through `exec` and from the image a real run starts from | A budget too small for Python started with no image, which `exec` never does (`src/vfs/programs/image.py`) | none; it reaches no line its twin does not, INFERRED | high |
| `tests/shell/test_page_counts.py::test_the_counts_add_up` | 1 | near none | Remove | That passing plus failing is the total | The script computes passing as total less failing (`scripts/shell_page_counts.py:54`), so the first assertion cannot fail. The first test of the file holds the page, which a decision asks for | An empty `found/` folder | none; the script is outside `src/vfs` | high |
| `tests/shell/test_programs.py::test_a_step_with_a_list_is_one_call_of_its_verb` (`:1106-1135`) | 7 | 230.70 | Keep, cheaper | A step fed a list calls its verb once, whatever the list's length | The assertion is a list of verb names. The test writes 2,000 files in a loop of single calls (`:1123-1128`). One `write` of a list of entries, as `tests/shell/test_engines.py:148-152` does with its files, gives the same world. The size matters to the two `traverse` lines, whose default limit is what separates them; about 20 files would do for the other five | Nothing | none | high |
| `tests/shell/test_programs.py`, `SERVED_GREP` 46, `SERVED_LINES` 59, `SERVED_FIND` 34 | 139 | about 45 saved (INFERRED) | Keep, cheaper | A `grep` or `find` that vfs serves from its index prints what the library prints, at a counted number of calls | Each test builds one world for the library (`:84-95`) and an equal one for the served run (`:158`, `:272`, `:474`). The lines only read. `tests/shell/test_search_bounds.py:298-312` already runs both over one file system | Nothing | none | high |
| `tests/shell/test_search_bounds.py::test_a_count_fetches_the_same_rows_whatever_the_tree_holds` (`:505`) | 5 | about 30 (INFERRED; the file's longest test is 7.60) | Keep, cheaper | A count before a scan fetches a bounded number of rows | It writes 40 and then 400 files singly (`:473-474`) for each of five lines. One batched write does the same | Nothing | none | high |
| `tests/shell/test_engines.py::test_a_statement_count_grows_with_the_chunks_of_the_list` (`:131`) | 5 | 36.66 on three of the five | Keep, cheaper | The statements a list costs grow by chunk and never by path | Five programs each build the same 3,000-file world and only read it. One world for the engine serves all five | Nothing, if the first line that loads the grants stays before the count | none | medium |
| `tests/shell/test_programs.py`, the two tests of two hundred files (`:374`, and the `find` twin at `:529`) | 2 | about 6 (INFERRED) | Keep, cheaper | One verb call for a whole tree | 200 single writes each; batch them | Nothing | none | high |
| `tests/programs/test_door.py::test_an_edit_past_the_body_bound_is_refused` (`:603`) | 1 | 9.98 | Keep, cheaper | An edit through the door that would pass 4 MiB is refused and changes nothing | The bound is set at `src/vfs/programs/door.py:560`. The test makes 4,194,304 one-character replacements to pass it. The same body with `old` of 1,024 characters and `new` one longer passes the same bound with 4,096 | Nothing | none | high |
| `tests/programs/test_javascript_runs.py::test_types_are_read_by_the_extension_and_in_bun_code`, `test_a_name_that_matches_two_files_is_refused`, `test_a_first_line_runs_in_an_es_module_and_not_in_commonjs`, `test_timers_and_promises_settle_before_the_run_ends`, `test_console_log_replaces_nothing_and_crypto_has_no_sha_1` | 5 | not known | Unsure | What the `js` program does with types, timers, first lines and `console.log` | These test the program and no line of vfs. `wasiverse` is pinned exactly (`pyproject.toml:47`), so they can go red only in a change of that pin. They do hold sentences of `documentation/reference/programs.md` | The one warning that an upgrade made the page false. Running them only when the pin or the page changes keeps that; whether the selection is worth its upkeep was not settled | none | low |

## Kept, by what they pin

| Tests | Collected | What they pin |
|---|---|---|
| `tests/programs/test_caller_files_writes.py` | 139 | Which verb each change of a file is, the version it is held to, appends, shared bodies, doubt and refusal. Each case is a different way to lose a caller's bytes, and most docstrings name the fault |
| `tests/programs/test_caller_files.py`, less the errno table | 72 | Windows, a file changed between two reads, listings, trash, what a caller may see |
| `tests/programs/test_words.py`, `test_word_scripts.py` | 95 | Who may run a word, what a run is handed, each end, the threads. All on a double, so none starts a program |
| `tests/programs/test_limits.py`, `test_limit_runs.py` less one | 46 | Budgets, places, cancel and deadline. The run file is the only proof that the real program meets each limit |
| `tests/programs/test_door.py` less one, `test_door_runs.py` | 52 | What each tool sends, refuses and leaves as a stamp; the real clients in three languages |
| `tests/programs/test_python_image.py`, `test_python_runs.py` | 64 | When the image is loaded, made again or refused; imports, rights, nothing carried from one run to the next |
| `tests/programs/test_javascript_runs.py`, the rest | 26 | Rights of an imported file, a refused save, counted verb calls, the stored databases |
| `tests/programs/test_store.py`, `test_two_engines.py`, the three small run files, `test_word_runs.py`, the rest | 53 | The program store, the two engines in one process and after a fork, real programs as their caller |
| `tests/shell/test_host.py`, the rest | 150 | Every request is a public verb with the caller's authority; caching, deadlines, output, cancel, forks. The two that start fresh interpreters (one is 10.99 s) guard faults no in-process test shows |
| `tests/shell/test_programs.py`, the rest | 262 | The verbs with no Unix name, misuse messages, the 44 forms handed to the library, 39 `find` and 5 recursive `grep` cases |
| `tests/shell/test_search_bounds.py`, `test_search_plan.py`, `test_patterns.py`, the rest | 165 | The bounds of a scan and a walk, by counted calls; the option parser; pattern translation |
| `tests/shell/test_refusal_words.py`, `test_budgets.py` | 157 | The words and kinds of each refusal; every budget. The eight bad shapes on each of two faces look alike, and stay: `""`, `0`, `[]` and `False` are the shapes a falsy test lets through, and each face has its own entry |
| `tests/shell/test_line_turns.py`, `test_lines.py`, `test_session_lines.py`, `test_session_lookup.py` | 119 | A line's turn comes back however it ends; what a session's line may see. Concurrency and cancellation |
| The rest of `tests/shell/` | 120 | Lookup, first lines, skills, listing pages, values, engines, host components, manuals, two counts of the page |

## Costly shapes

- Single writes in a loop. 2,000 of them take about 30 s, near 15 ms each (INFERRED from 230.7 s over seven parameters). `Entry` lists to one `write` are used beside them in the same directory.
- The seed world. `_seeded` writes 14 files and makes 5 directories one call at a time (`tests/shell/test_host.py:95-109`), and `_world` adds seven more (`tests/shell/test_programs.py:40-52`). At 15 ms a call one world is about 0.3 s (INFERRED), and the 461 tests of `test_programs.py` outside the seven above average 0.64 s. Batching the files inside `_seeded` and `_world` is one change that reaches several hundred tests in both files, and it needs no test to be rewritten.
- `tests/programs/test_javascript_runs.py::fs`: 60 set-ups, 17.20 s. Two `put` calls, three grants and two postures each.
- The saved image of Python: 13.57 s, once a run, waited for by every worker that needs it (`tests/programs/conftest.py:46-68`). It is already shared as well as it can be.
- Python started with no image: `test_caller_files_runs.py` (3 ids) and `test_caller_files_write_runs.py` (3 ids, five starts) call `run_async` with no `snapshot`. The saved image could be handed to them; what that saves was not measured (INFERRED to be worth a look).
- The sample of language cases is taken by position (`chosen[::SAMPLE]`, `tests/shell/test_host.py:132`). One new case moves every later choice, so a red test can come from a case the change did not touch.

## Gaps noticed

- No program-tier case of `cp`, `mv` or `chmod` runs on the vfs host, and three `cp` and `mv` cases are known to differ there (`agents/2026-11-22-a-file-carries-its-executable-bit/reviews/2026-12-06-code-review-2.md:40`, `:49`). The time the language sample gives back would pay for them many times.
- `cp` and `mv` onto an occupied target run on no server engine. `tests/shell/test_engines.py:63` has the Postgres leg and holds no such line.
- `tests/shell/test_host.py::test_a_closed_storage_reads_as_permission_denied` accepts "Permission denied" or "No such file" (`:1186`). The two say different things about a hidden path, so a change from one to the other passes.
- `tests/shell/test_programs.py:829` makes a list `kept` that nothing fills, and `:839` asserts it is empty. The assertion holds nothing.

## Not read, or not settled

- Seconds are known by test for 13 ids of the area and by file for four files. No figure was found for the other 38 files, so their total is not given.
- No row of the mutant ledger names a test of this area, so no verdict rests on one. Several docstrings name the mutant they were written against.
- No Merge or Remove row was checked against a coverage run. None was found to be the only test of a line of `src/vfs`, by reading alone.
- The count of 57 cases that reach the vfs host is a text scan and not a trace of the requests each case makes.
- The Rust sources were read only as far as `corpus.rs` and `module_laws.rs`.
