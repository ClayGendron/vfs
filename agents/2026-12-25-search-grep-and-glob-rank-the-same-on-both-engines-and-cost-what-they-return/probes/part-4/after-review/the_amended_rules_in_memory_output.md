# Output of `the_amended_rules_in_memory.py`

Run on 2026-12-25 over `src/` as at `0b0dbfda`, one run a line, with `PYTHONPATH=.:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review uv run pytest -q -n 0 --no-cov -p the_amended_rules_in_memory <node>` and `VFS_TEST_POSTGRES_URL` set to the Postgres 16 of this machine. Decisions 9, 10, 12 and 16 are in place; the Rust rules of decisions 1 to 8 are not.

- `tests/storage/database/test_search.py::TestRounds`: 2 passed
- `tests/storage/database/test_search.py::TestProbes`: 5 passed
- `tests/storage/database/test_search.py::TestBudgets`: 13 passed
- `tests/storage/database/test_search.py::TestLiveSet`: 11 passed
- `tests/storage/database/test_search.py::test_a_partial_callers_candidate_list_travels_in_slices_of_the_budget`: 2 passed, SQLite and Postgres
- `tests/storage/database/test_search.py::test_a_partial_search_builds_the_clause_fan_only_where_a_leg_reads_it`: 4 passed, SQLite and Postgres
- `tests/storage/database/test_search.py::test_a_partial_callers_visible_corpus_seeks_the_docs_from_the_visible_set_on_sqlite`: 1 passed
- `tests/storage/database/test_lexical.py::TestDeltaStatistics::test_concatenated_segments_rank_as_the_oracle_does`: 1 failed, "chunk_ranking() missing 2 required positional arguments: 'executor' and 'deadline'"
