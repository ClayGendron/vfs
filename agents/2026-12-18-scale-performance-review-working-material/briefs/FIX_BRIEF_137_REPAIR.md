# Brief: four small fixes to the repair of pull request 137 of `claygendron/vfs`, tests first

You are the one fixer of this job and you have the machine to yourself (4 cores, 15 GiB). Pull request 137 was
repaired by a builder; an independent review of that repair found no leak and no wrong answer, and four small
defects that keep behaviour when fixed. You fix those four, each with a test written and seen failing first, prove
them with counts, and stop. You do not push.

## The standard

The owner wants high performance AND a simple, maintainable design, and has warned against "overfitting to the
benchmark". Each fix below is a few lines. If one turns out to need a new mechanism (a new table, cache layer,
profile field, statement shape or more than about 40 lines of source), do NOT build it: say what you found and
stop on that item. Never loosen a pin, skip a test, change a threshold so a number passes, or touch the benchmark
harness or its `accepted.py`. Do not build anything this brief does not list (in particular: do not rewrite the
Postgres vector statement into a `LATERAL` form, do not force custom plans for the index pass, do not change the
rights cache; those are recorded for the owner).

## Where

- Worktree and branch: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137`, branch
  `perf/google-drive-scale-performance`, tip `d5c44c30` (code head `4b112b94`). Commit there, one commit per fix,
  each message naming the change in words. NEVER push, rebase, amend, or touch another worktree or `/home/user/vfs`.
- `dev` for comparison: `/tmp/claude-0/s/369549116152/scratchpad/wt/dev` (`29591618`). The pull request before the
  repair: `git show 1bc11eba:<path>` in the worktree.
- Read first: `AGENTS.md` at the worktree root (the working agreement), then `context/standards/how-we-code.md`
  and `context/standards/testing.md` where a question of pattern comes up.
- The reviewer's scripts and outputs (read-only evidence; adapt copies under your own scratch directory):
  `/tmp/claude-0/s/369549116152/scratchpad/agents/rev137b/` (`prof_search.py`, `sqlite_agg_eqp.py`,
  `settings_leak.py`, `mkgrants.py`, `probe_ladder.py`, and mutant trees `M1` … `M7`).
- Postgres 16.16 with pgvector 0.8.1 at `127.0.0.1:15416`, role `vfs` / password `vfs`, superuser. If it is down,
  `pg_ctlcluster 16 main start`. Create your own databases named `fix137b_*` (with `CREATE EXTENSION vector`) and
  drop them when done. Never touch `vfs_bench_tpl_*`. The engine test legs read `VFS_TEST_POSTGRES_URL`.
- Scratch: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix137b/` only.

## The four fixes

1. **The clause fan is built on every search and thrown away, sometimes twice** (`lexical.py` `_visible_corpus`,
   near line 584; `rights.py` `Visibility.clauses`, near line 756; `search.py` `_vector_leg`). `_visible_corpus`
   calls `view.clauses()` unconditionally, then uses `view.entries()` where the dialect joins a range list and never
   reads the clauses; the Postgres vector leg builds them again; `clauses()` is not cached. Measured by the
   reviewer: at 10,000 grants on Postgres the clause expressions cost 3.8 s of a 4.2 s lexical search, about
   160,000 SQLAlchemy operator calls, on the event loop. Fix: build the clauses only on the branch that reads
   them, and hold them on the view for the call as `_row_predicates` already is (check what the cache key must be:
   `clauses(entry)` takes a table). Test: count how many times the clause fan is built during one search for a
   partial caller, with a spy, on both engines: zero where the visible set serves the read, at most one otherwise.
   Count calls, never time. Report the lexical and hybrid search at 1,000 and 10,000 grants before and after
   (statements, bytes sent, and the profiled call count of the clause builder).
2. **On SQLite the visible-corpus aggregate reads every doc row of the epoch on every partial search**
   (`lexical.py` `_visible_corpus`, near line 590): `docs.join(visible)` plans as a scan of `vfs_lex_docs` by epoch
   with a probe of the visible set; 908,000 VM steps for a caller with one grant over 56,171 rows. `1bc11eba` drove
   the join from the visible set with `pinned_join(visible, docs, ...)`, which SQLite seeks in proportion to what
   the caller sees. Restore that one join order (not the rest of `1bc11eba`'s combined statement). Check Postgres
   keeps its plan and its counts. Test: the plan shape on SQLite (`EXPLAIN QUERY PLAN` names a search of
   `vfs_lex_docs` by the entry index driven from the visible set), or VM steps counted at two corpus sizes with a
   caller whose visible set is the same in both; no clock.
3. **The planner-settings test cannot see session scope** (`tests/storage/database/test_caller_rights.py`, near
   line 349, `test_the_range_settings_hold_in_the_partial_read_and_leave_the_connection_as_found`). A mutant that
   sends `set_config(..., false)` passes, because the read transaction rolls back and undoes a session-level
   setting too. Make the test observe the connection after a transaction that COMMITS (a partial caller's write, or
   whatever committing path issues the range settings), so the mutant fails. Prove it: apply the mutant to a copy
   (never to the checkout), run the test against the copy, see it fail; run it on the real tree, see it pass.
4. **The pin in `tests/storage/database/test_statistics.py` was loosened by the pull request** from
   `statement.count(group) == 1` to `carries_rights(statement)`, and its index set widened from `PATH_INDEXES` to
   `GLOB_INDEXES`. The statement shape did change on purpose (one statement carrying the caller's rights
   predicate, which is the better shape at 10,000 grants), so `dev`'s exact pin cannot return. Tighten the pin to
   what the present shape guarantees: for example that the rights predicate appears exactly once per statement and
   that the plan uses one of the indexes the present shape is meant to use, no wider. If the present assertions are
   already the tightest true statement, say why in your report and change nothing.

## How to work

- Before you start: `git fetch origin`, then say in one line where `origin/dev`, `origin/main` and the branch stand.
- Tests first: write the test at the layer the behaviour lives, run it, see it fail for the right reason, then
  fix, then see it pass. Keep the failing output for your report.
- This is a uv project: `uv run ...` from the worktree root. No Rust changes are expected; do not run `uv sync`.
  Every shell command gets a timeout of about twice a stated estimate; a timeout that fires is a finding.
- Do not run the whole suite or `scripts/ci.sh`. Run the test files you touched and those covering the code you
  touched (`tests/storage/database/test_search.py`, `test_lexical.py`, `test_vector_leg.py`, `test_caller_rights.py`,
  `test_rights.py`, `test_statistics.py`, `tests/storage/test_conformance.py -k "search or vector"`), on SQLite and
  on Postgres (`VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/fix137b_tests` or as
  `tests/conftest.py` expects), at most 3 workers; then `uv run ruff check src/ tests/`,
  `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`. All clean when you finish. CI holds 100%
  coverage: every line you add is exercised by a test, and no line you leave is now unreachable.
- House rules: imports at the top of the file; comments at most 2 lines; no spec or review numbers in code
  comments or docstrings; `assert` narrows and never validates; follow the file layout in `AGENTS.md`. Never run
  `git checkout -- <file>`, `git restore` or `git stash`; undo an experiment from a backup copy in your scratch.
- Anything you write under `agents/` is impersonal (no person, no "I", "we" or "you", no mention of an agent or a
  developer) and one line per paragraph.
- Commit messages end with the attribution lines your own session instructions give.

## Proof at the end

1. With all code committed, note the commit (`git rev-parse --short HEAD`) and run the benchmark on it, both
   engines, `--fronts all`, writing `results/<that commit>_postgres_small.json` and `..._sqlite_small.json` under
   `agents/2026-12-16-google-drive-scale-performance/` (about 8 minutes on Postgres, 6 on SQLite). Environment:
   `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
   `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
   `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`. Follow the harness README and the earlier
   scripts in `/tmp/claude-0/s/369549116152/scratchpad/bench/v4/`.
2. `compare --strict-gate` of the new file against `results/29591618_<engine>_small.json` (`dev`), against
   `results/1bc11eba_*` (the pull request before any repair) and against `results/4b112b94_*` (before your work).
   Save the three outputs per engine under your scratch directory. Against `4b112b94` there should be no
   regression line; explain any that appears.
3. Remove `results/4b112b94_*` (superseded by your head), regenerate `results.md` from every file left in
   `results/` with the in-tree harness's `report`, and commit the new result files and the page.

## Report back (your final message)

Short sentences, one idea each. (1) For each of the four: fixed or not, the commit, the test (name, and the
failing output before the fix in one line), what changed and how many source lines, the count before and after.
(2) Anything you did not fix and why. (3) The compare summaries (regressions / improvements / exit) for the three
baselines on both engines, and every regression line against `4b112b94`. (4) `git diff --shortstat 4b112b94..HEAD
-- src crates tests`. (5) The checks you ran and their results. (6) Anything that surprised you.
