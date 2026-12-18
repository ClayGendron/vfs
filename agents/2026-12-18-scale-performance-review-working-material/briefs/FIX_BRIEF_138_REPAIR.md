# Brief: three small fixes to the repair of pull request 138 of `claygendron/vfs`, tests first

You are the one fixer of this job and you have the machine to yourself (4 cores, 15 GiB). Pull request 138 stores a
heavy caller's grants in tables (`vfs_rights_spans`, `vfs_rights_roads`, `vfs_rights_span_state`) so reads join them
instead of binding the grant list. A builder repaired it; an independent review of that repair found no leak and no
wrong answer (2,475 parity comparisons per engine, 0 mismatches), and three defects that keep behaviour when fixed.
You fix those three, each with a test written and seen failing first, prove them with counts, and stop. You do not
push.

## The standard

The owner wants high performance AND a simple, maintainable design, and has warned against "overfitting to the
benchmark". The review's design recommendation is that this stored-rows-per-caller mechanism be respecified later;
that is the owner's decision and NOT your job. So every fix here must be small and must not add mechanism: prefer a
subtraction. If one turns out to need a new table, a new profile field, a new background step, or more than about
50 lines of source, do NOT build it: say what you found and stop on that item. Never loosen a pin, skip a test,
change a threshold so a number passes, or touch the benchmark harness or its `accepted.py`. Do not build anything
this brief does not list. In particular do not change: the group-grant rewrite of every stored member, the queue
cap of 256, the vector leg or the candidate fan (they still bind grants; recorded for the owner), the threshold of
32, or anything in `search.py`, `lexical.py`, `embed.py`, `dialects.py` (byte-identical to the base today; keep them
so unless fix 2 truly needs the profile, and then say so).

## Where

- Worktree and branch: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138`, branch
  `perf/arch-1-grant-materialization`, tip `c4030d3f` (code head `5d77a860`), clean. Commit there, one commit per
  fix, each message naming the change in words. NEVER push, rebase, amend, or touch another worktree or
  `/home/user/vfs`.
- The base this branch sits on (pull request 137, fixed): commit `8ec2fb58` (`git show 8ec2fb58:<path>`); its
  benchmark files are `results/7e3d8c75_*`.
- Read first: `AGENTS.md` at the worktree root (the working agreement), then `context/standards/how-we-code.md`
  and `context/standards/testing.md` where a question of pattern comes up.
- The reviewer's scripts and outputs (read-only evidence; adapt copies under your own scratch directory, never
  write into its directory or into the checkout except your commits):
  `/tmp/claude-0/s/369549116152/scratchpad/agents/rev138b/` — `scale/b9.py`, `scale/p14_ls_plan.py`,
  `scale/p4_pg_plans.py`, `scale/explain.py`, `scale/seed.py`, `scale/plans/` (the plans quoted below),
  `sec/probe_b.py` (the interrupted writer), `sec/probe_a.py` and `sec/parity.py` (the parity probe),
  `proto/pp.sql`, `proto/pp2.sql` (a `LATERAL` range read that stayed bounded), `mut/` (nine mutants).
- Postgres 16.16 with pgvector 0.8.1 at `127.0.0.1:15416`, role `vfs` / password `vfs`, superuser. If it is down,
  `pg_ctlcluster 16 main start`. Create your own databases named `fix138b_*` (with `CREATE EXTENSION vector`) and
  drop them when done. Never touch `vfs_bench_tpl_*`. The engine test legs read `VFS_TEST_POSTGRES_URL`.
- Scratch: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix138b/` only.

## The three fixes

1. **On Postgres a stored caller's `ls` and `glob` read every road of the caller for one directory.**
   `rights_materialization.py` near lines 399-409 (the road leg of `visible_children_select`) filters
   `principal_id, stamp, keeps_folders, parent_path`, which is a prefix of the primary key of `vfs_rights_roads`.
   But `ix_vfs_rights_roads_child` (`models/rows.py:1066`, `ROADS_CHILD_INDEX`) shares the first three columns, and
   when the stamp is new to the statistics (that is, after every rights change) Postgres picks the child index and
   filters `parent_path` row by row: `Index Scan using ix_vfs_rights_roads_child … Rows Removed by Filter: 40115`.
   Measured: at 10,000 grants `ls /common` (10 rows) reads about 21,000 blocks stored against 46 inline; `glob`
   21,017 against 11; at 1,000 grants 899 and 916. The base reads 26 for the benchmark's warm `ls`.
   Preferred fix, a subtraction: drop the child index, and make `road_hint_column` seek through the primary key
   (`parent_path` = the entry's parent, `child_name` = the entry's name; check how the entry row or the listing
   statement already holds its parent path and name, and that the root and trailing-slash cases are right). Then
   the SQLite `INDEXED BY` hint on that lookup and the `ROADS_CHILD_INDEX` constant go too, if SQLite seeks the
   primary key without it — prove that with the plan before and after statistics load (the earlier flake on this
   stack was exactly a plan that differed before the statistics load). If the primary-key seek cannot express the
   hint, the alternative is to lead the child index with `child_path`; say which you chose and why.
   `SCHEMA_FORMAT_VERSION` stays 42 (the pull request owns that version; no release has shipped it).
   Test: on Postgres, at a stamp the statistics have not seen (store the caller, change its rights so the stamp
   moves, let it be stored again, do NOT analyze), the road leg and the hint each seek the primary key
   (plan names the primary key index and no filter-removed rows on `parent_path`), or count buffers at two road
   counts for the same listed directory and assert they do not grow with the caller's roads. On SQLite, the plan
   shape with and without loaded statistics. Counts or plan shapes, never time. Report blocks for `ls` and `glob`
   at 1,000 and 10,000 grants before and after, stored against inline, on a stamp unseen by statistics.
2. **On Postgres a stored caller's lexical visible-corpus aggregate can become a scan of the whole corpus.**
   `ranges.py` near lines 122-125 and `_stored_arms` near 531-545: the stored `rng` arm joins
   `path > lo AND path < hi` through `_range_select`. With current statistics at 1,000 grants Postgres planned
   `Parallel Seq Scan on vfs_entries` (80,132 rows) with an index probe into `vfs_rights_spans` per row: 893,061
   blocks and 1.9 s for the aggregate against 7,728 inline; the whole `search` read 1,110,252 blocks against
   224,919 (`scale/plans/g1k_search_stored.txt`). At 10,000 grants the plan happened to stay bounded (71,342 against
   40,239). First find out why the bound-values path does not do this (read `_range_select`, `pinned_join`,
   `range_fence`, `range_settings` and how the inline arms hold their join order) and make the stored arm hold the
   same order by the same means: the spans drive, the entries are sought by index range. The reviewer's `LATERAL`
   prototype did the read in 7,554 blocks at 1,000 grants and 70,920 at 10,000; use `LATERAL` only if the existing
   means cannot hold the order, and keep SQLite's statement as it is (SQLite's plan is already pinned by a test).
   Every statement that reads the stored arms gets the fix, not only the aggregate (list them in your report:
   `visible_entries`, grep, glob, traverse, listing, as applies).
   Test: on Postgres, a stored caller with enough range grants and a corpus large enough that the planner's
   estimate favours the scan (reproduce the bad plan in the test fixture first, with `ANALYZE` run; if the scan
   cannot be reproduced at test size, pin the plan shape: the entries are reached by an index scan nested under
   the spans, and no sequential scan of `vfs_entries` appears). Report blocks for the aggregate and the whole
   lexical search at 1,000 and 10,000 grants before and after, with fresh statistics and at a stamp unseen by them.
3. **Rows from an interrupted background write are never swept.** `_is_stale`
   (`rights_materialization.py` near line 555) reads state rows only, and the writer puts the state row last, so a
   writer stopped after its spans and before its state row leaves span and road rows with no state row. They are
   inert (no reader joins a key without a state row), and they live forever: 188 span rows and 79 road rows
   outlived a rebuild on both engines (`sec/probe_b.py`). `stop_rights_materialization` cancels the writer on every
   close, so this happens in ordinary operation. Fix, a few lines inside the existing sweep slice: also remove span
   and road keys that have no state row and whose stamp is below the caller's live stamp (never a key at the live
   stamp: a writer may be filling it right now; show that a slice in flight at the live stamp is left alone). Keep
   the sweep bounded per slice and each slice its own transaction, as now. Check the delete seeks an index on both
   engines (plan shape) and does not scan the span table per slice in a way that grows with the table.
   Test: interrupt a write after its spans (the existing tests have a seam or a pattern for this; `probe_b.py`
   shows one), move the stamp, run the sweep, assert the orphan rows are gone and a current caller's rows and an
   in-flight key at the live stamp are untouched; both engines.

Also, with no behaviour change: in the docstring that describes the background writer (module docstring of
`rights_materialization.py` or `materialize_caller`), state the cost profile honestly in two or three sentences,
as `AGENTS.md` asks ("acknowledge the profile honestly in the docstring and name the future direction; never
convert the suboptimality into a declared limit"): a rights change that moves a group's stamp rewrites the stored
rows of every stored member (measured: one grant to a group of 100 members holding 1,000 grants each inserts
about 600,000 rows), and a queue past its cap leaves the overflow inline until those callers read again. No
numbers that will rot beyond one measured example; no spec or review numbers.

## How to work

- Before you start: `git fetch origin`, then say in one line where `origin/dev`, `origin/main` and the branch stand.
- Tests first: write the test at the layer the behaviour lives, run it, see it fail for the right reason, then
  fix, then see it pass. Keep the failing output for your report.
- This is a uv project: `uv run ...` from the worktree root. No Rust changes are expected; do not run `uv sync`.
  Every shell command gets a timeout of about twice a stated estimate; a timeout that fires is a finding.
- Do not run the whole suite or `scripts/ci.sh`. Run the test files you touched and those covering the code you
  touched (`tests/storage/database/test_rights_materialization.py`, `test_rights.py`, `test_caller_rights.py`,
  `test_search.py`, `test_lexical.py`, `test_statistics.py`, the listing and glob test files,
  `tests/storage/test_conformance.py -k "rights or ls or glob or search or material"`, and `tests/lint`), on SQLite
  and on Postgres (`VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/fix138b_tests` or as
  `tests/conftest.py` expects), at most 3 workers; then `uv run ruff check src/ tests/`,
  `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`. All clean when you finish. CI holds 100%
  coverage: every line you add is exercised by a test, and no line you leave is now unreachable. Run a new plan
  pin alone at least six times: a pin that passes some runs and not others is not a pin.
- After the fixes, run the reviewer's parity probe (`sec/probe_a.py`, a copy) on both engines and report the
  mismatch count; it must be 0.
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
   builder's scripts in `/tmp/claude-0/s/369549116152/scratchpad/agents/fix138/`.
2. `compare --strict-gate` of the new file against `results/7e3d8c75_<engine>_small.json` (the base) and against
   `results/5d77a860_*` (before your work). Save the outputs per engine under your scratch directory as
   `cmp_<engine>_vs_base.txt` and `cmp_<engine>_vs_5d77.txt`. Against `5d77a860` there should be no regression
   line; explain any that appears. Note that the benchmark's stored callers may run on stamps with fresh or stale
   statistics by accident; say which your numbers are.
3. Remove `results/5d77a860_*` (superseded by your head), regenerate `results.md` from every file left in
   `results/` with the in-tree harness's `report`, and commit the new result files and the page.

## Report back (your final message)

Short sentences, one idea each. (1) For each of the three: fixed or not, the commit, the test (name, and the
failing output before the fix in one line), what changed and how many source lines added and removed, the count
before and after. (2) Anything you did not fix and why. (3) The compare summaries (regressions / improvements /
exit) for both baselines on both engines, and every regression line against `5d77a860`. (4)
`git diff --shortstat 5d77a860..HEAD -- src crates tests`. (5) The checks you ran and their results, the parity
mismatch count per engine. (6) Anything that surprised you, and anything in the stored design you now think is
wrong that this brief did not name.
