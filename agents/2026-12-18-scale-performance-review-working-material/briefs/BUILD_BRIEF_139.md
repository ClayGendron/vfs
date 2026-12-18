# Brief: bring pull request 139 of `claygendron/vfs` onto its redesigned base, then repair it, tests first

You are the one builder of this job and you have the machine to yourself (4 cores, 15 GiB). Pull request 139
(`perf/arch-2-recursive-cte-traverse`, schema 43) does two things: it widens the edge indexes into covering
"adjacency" indexes, and it answers a graph traversal (`traverse`, with its `neighborhood`, `outbound`, `inbound`
and `meet` forms) with one recursive SQL statement where the code before it walked the graph one depth per round
trip. It was written on top of an early head of pull request 138. Pull request 138 has since been redesigned and
pushed, and pull request 137 beneath it repaired. Your job has three parts: (A) merge the new base into this
branch, (B) fix this pull request's review findings, each with a test written and seen failing first, (C) return
the facts the owner needs to decide how far the recursive statement should reach. You do not push; the work is
reviewed after you finish.

## The standard you are held to

The owner wants high performance AND a simple, maintainable design, and has warned against "overfitting to the
benchmark". So:

- **Subtract before you add.** A fix that removes code beats one that adds a mechanism. If a finding can only be
  fixed with a new table, a new cache, a new background task or more than about 80 lines of source, do NOT build
  it: write down what you found and the options, and move on. Narrowing where the recursive statement is used,
  and letting the walk that existed before answer the rest, is a legitimate fix where a count shows the
  statement loses there.
- **Fix the cause, not the number.** Never move a threshold so that a benchmark row goes green. A constant you
  add or change needs a reason that holds at every size. Never loosen a test pin, never skip a test, never add
  or change an entry in the benchmark's `accepted.py`, never edit the benchmark harness.
- **A read costs in proportion to what it returns** (`AGENTS.md`, "The reference deployment"): about 150,000 verb
  calls a day, three in four of them reads, an agent waiting on each. A traversal with `limit=10` must not build,
  sort or ship the whole reachable graph, on either engine.
- **Every statement stays bounded** in binds, rows shipped and work, at a dense graph and at a caller of 10,000
  grants. Chunk by the declared budgets (`AGENTS.md`, "Production posture").
- **Both engines.** SQLite and Postgres both get the fix and a test, unless the defect exists on one only.
  Postgres drives the design; SQLite is held to the same standard within it. Per-engine statements are fine. Do
  not build a SQLite-only mechanism; report the need instead.
- **`assert` narrows, never validates.** `python -O` must change no behaviour.

## Where

- Worktree: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr139`. It is on a detached head at `fc2cb009` with a
  built virtual environment. First `git fetch origin`, then `git checkout -B perf/arch-2-recursive-cte-traverse
  origin/perf/arch-2-recursive-cte-traverse` (tip `828dd075`, two commits by the pull request's author on
  `39e0e731`). Commit there. NEVER push, rebase, amend a pushed commit, or touch another worktree or
  `/home/user/vfs`.
- The new base: `origin/perf/arch-1-grant-materialization` at `e10c263e`. A built checkout of it is
  `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138` (read-only for you).
- Read first: `AGENTS.md` at the worktree root (all of it; after the merge it is the base's), then
  `context/standards/how-we-code.md` and `context/standards/testing.md` where a question of pattern comes up.
- After the merge the tree holds the work directory `agents/2026-12-16-google-drive-scale-performance/`:
  - `reviews/2026-12-16-code-review.md`, section "Third change": this pull request's findings, with reproduction
    scripts under `reviews/repro/travscale139` and `reviews/repro/travsec139` (they hold absolute paths and
    database names of the review's scratch tree; adapt copies under your scratch directory).
  - `specs/recursive-cte-graph-traversal.md`: this pull request's own spec.
  - `specs/grants-read-through-the-closure.md` and `reviews/2026-12-17-code-review-grants-read-through-the-closure.md`:
    what the base now is. Read both before you resolve a conflict.
  - `bench/README.md`: the benchmark. Committed result files: `results/fb642216_*` (the base, pull request 138's
    source head), `results/7e3d8c75_*` (pull request 137), `results/fc2cb009_*` (this pull request before your
    work, on the old base), `results/29591618_*` (`dev`).
- Postgres 16.16 with pgvector 0.8.1 at `127.0.0.1:15416`, role `vfs` / password `vfs`, superuser (always
  `PGPASSWORD=vfs`; if it is down, `pg_ctlcluster 16 main start`). Postgres 17, 18 and 19 run in Docker at ports
  15417, 15418, 15419, same role, database `vfs`; do not stop or remove the containers. Create your own
  databases or schemas named `fix139_*` (with `CREATE EXTENSION vector` where a database is new) and drop them
  when done. Never touch `vfs_bench_tpl_*` except as part B's benchmark step says. The engine test legs read
  `VFS_TEST_POSTGRES_URL`.
- Scratch: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix139/` only.

## Part A: merge the new base

`git merge origin/perf/arch-1-grant-materialization` (a merge commit; never a rebase). Expect real conflicts.
What changed beneath this pull request:

- **The per-caller stored grants are gone**: `rights_materialization.py`, the tables `vfs_rights_spans`,
  `vfs_rights_roads`, `vfs_rights_span_state`, the background writer, its queue, the sweep and the stamp bit.
  This pull request's `traverse.py` uses names that no longer exist: `road_hint_column` and `view.materialized`
  (about five places), and it edits `rights_materialization.py`. Also gone or renamed:
  `request_rights_materialization`, `materialize_caller`, `should_materialize`, `sweep_stale_caller_spans`,
  `RIGHTS_MATERIALIZATION_NAME`, the `caller_spans` / `materialized` / `level` keywords of `row_visible` and
  `visible_entries`; `_INLINE_OPEN_LIMIT` is `INLINE_OPENS`, `_owner_in` is `_one_of`.
- **How a statement learns the caller's rights now**: through the view (`Visibility` in `rights.py`):
  `entries()`, `narrow()`, `row_predicate()`, `grants_read`. On Postgres a caller of more than 8 pieces has its
  grants read by the statement itself through `vfs_principal_closure`; every other caller, and every SQLite
  caller, is sent its pieces. The base's `traverse.py` already carries rights this way: read how it does, and
  make the recursive statement carry rights the same way, through the view's own methods, with no second way of
  spelling a caller's rights. Each embedding of the rights predicate in one statement is its own read of the
  grants (about 175 blocks at 10,000 grants), so embed it as few times as the statement needs.
- **The base's repair of pull request 137** (read `reviews/2026-12-17-code-review-repair-of-the-first-change.md`):
  planner settings are scoped to the transaction and nothing is set per connection; search and glob changes you
  must not undo. Take the base's version of everything this pull request did not mean to change, including the
  whole work directory under `agents/`.
- **Schema.** The base is schema 42. This pull request stays the next number, 43, and holds only what it adds
  (the adjacency indexes).
- Rust changed beneath you (pull request 137's term interner): after the merge run
  `uv sync --all-extras --group dev --reinstall-package vfs-py` in the worktree (about 5 minutes) and
  `cargo test -p vfs-core`.
- Then get green: the test files this pull request touched (`git diff --stat 39e0e731..828dd075 -- tests`) and
  the base's `tests/storage/database/test_grants_read.py`, `test_roads.py`, `test_rights.py`, `test_ranges.py`,
  on SQLite and on Postgres 16, at most 3 workers; `uv run ruff check src/ tests/`,
  `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`. Commit the merge, then the fixes that
  make it green, each named in words.

## Part B: the findings (a direction each, not an order; a simpler true fix wins)

Line numbers are those of `fc2cb009`; find the code again after the merge.

1. **`meet` is a nested loop over the recursion, and returns a truncated answer on a dense graph**
   (`traverse.py:872-880`; `repro/travscale139/probe.py`: 51,990,219 rows removed by the join filter, 36.5 s,
   2 nodes returned where the code before returned 7 in about 1 s). A wrong answer: test first, against the
   base's `meet` on a dense graph, both engines. If the recursive form of `meet` cannot be made correct and
   bounded simply, `meet` goes back to the base's walk.
2. **SQLite builds the whole recursion before the limit applies** (`traverse.py:794`, `1066`;
   `repro/travscale139/sqlite_limit.py`: depth 6 with limit 128 went from 102 ms to between 19 s and 68 s). Test
   by a count (VM steps or rows visited at two graph sizes with one small limit), never a clock.
3. **A small limit ships everything** (`traverse.py:588-592`, `740-747`: depth 2 with limit 128 from 0.96 MB to
   7.76 MB received; depth 6 with limit 10 from 44 KB to 9.18 MB). The rows a statement returns must be bounded
   by the limit and what the answer needs, on both engines.
4. **The overflow marker is the last row** (`traverse.py:1072-1078`): every row is transferred before the
   fallback is chosen, and then the iterative walk runs as well. A traversal that overflows must cost about what
   the walk alone costs, not the statement plus the walk.
5. **Deduplication on `(entry_id, depth)` expands a node once per depth** (`traverse.py:793`). On a graph with
   cycles or many paths this multiplies the recursion by the depth.
6. **The per-row rights check became an `assert`** (`traverse.py:1080-1084`, `1180-1184`). `python -O` removes
   it. No divergence was found in about 70,000 restricted traversals, so the statement's own filter appears
   right; still, a row the caller may not see must never leave the function because an `assert` was compiled
   out. Decide which it is: a narrowing statement after a real gate (then the gate must exist and be tested), or
   a check (then it is a real filter or refusal). Test under the property, not under `-O` itself.

Minor, each to measure and then fix where the fix is a restore or a few lines:
- **The adjacency indexes** are 58% larger than the edge indexes they replace; heap-only updates on weight
  updates fell from 85,417 to 0 and write-ahead log rose from 42 MB to 108 MB. Find which included column stops
  heap-only updates, and whether the recursive statement needs it in the index by a count (blocks with and
  without). Keep only what a count justifies; say what the write cost is after.
- **The statement cache** thrashes past 32 callers and raised `KeyError` 6 times in 3,200 forced races across
  threads. A cache that can raise must not; say whether it is needed at all once rights travel through the view.
- Three published claims (a 330-case fuzz, a 720-case bind test, an independent audit) have no artifact in the
  tree. Where the property is worth holding, there is a test in `tests/`; where not, say so in your report. Do
  not edit the pull request's description.

## Part C: the facts for a design decision (report only; build nothing beyond part B)

The owner's question: **should one recursive statement be how every traversal is answered, or a special case
beside the walk?** The gain measured by the first review is round trips on a remote Postgres: a depth-6
traversal went from 11 to 5. The losses are the findings above. After your fixes, give a table, both engines, from
counted runs (statements, round trips, bytes sent and received, blocks or VM steps), for the walk and for the
recursive statement side by side, over: depth 1, 2, 3 and 6; a sparse graph and a dense one (fan-out 50 and
more); limit 10, 128 and none; `neighborhood`, `outbound`, `inbound` and `meet`; a caller of 1 grant and of
10,000. Then answer in at most 300 words: where does the recursive statement win by a margin worth its code,
where does it lose, what is the simplest rule that sends each call to the right one (and can that rule be read
off the call's own arguments, with no statistics), and how many lines each choice keeps.

## How to work

- Before you start: `git fetch origin`, then say in one line where `origin/dev`, `origin/main`, the base and the
  branch stand.
- **Tests first.** For each finding: write the test at the layer the behaviour lives, run it, see it fail for the
  right reason, then fix, then see it pass. Tests count operations (statements, binds, rows, plan node names, VM
  steps), never elapsed time. Keep the failing output for your report. The CI coverage leg has no Postgres
  server: every line you add must be reached by a test that runs without one (compile a Postgres statement
  against the dialect and assert on its text where no server is needed).
- A plan pin asserts a count that holds on Postgres 15 to 19, never a plan shape that one version happens to
  choose. Run every plan pin you touch on 16, 17, 18 and 19.
- This is a uv project: `uv run ...` from the worktree root. Every shell command gets a timeout of about twice a
  stated estimate; a timeout that fires is a finding.
- Do not run the whole suite or `scripts/ci.sh` (the pull request's CI is the gate). Run the test files you
  touched and those covering the code you touched, on SQLite and on Postgres, at most 3 workers; then ruff check,
  ruff format --check and ty as above, and `uv run pytest tests/lint -n 0`. All clean when you finish.
- House rules that reviews enforce: imports at the top of the file; comments at most 2 lines; no spec or review
  numbers in code comments or docstrings; no numpy; the file layout in `AGENTS.md`. Never run
  `git checkout -- <file>`, `git restore` or `git stash` on a file with uncommitted work; undo an experiment from
  a backup copy in your scratch directory. To test a mutant, mutate a copy of the package in scratch, never the
  checkout.
- Anything you write under `agents/` is impersonal (no person, no "I", "we" or "you", no mention of an agent or a
  developer) and one line per paragraph.
- One commit per finding where you can, each subject naming the change in words. No model name in a subject or
  body beyond the attribution lines your own session instructions give.

## Proof at the end

1. The benchmark snapshots of schema 43 on this machine are stale: they were built by `fc2cb009` on the old base
   and hold tables that no longer exist. Rebuild them on your final head for both engines with the in-tree
   `build` (see `bench/README.md`; it replaces `vfs_bench_tpl_small_s43` and the SQLite file of schema 43; touch
   no other schema's snapshot). Environment:
   `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
   `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
   `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`.
2. With all code committed, note the commit (`git rev-parse --short HEAD`) and run the benchmark on it, both
   engines, `--fronts all`, writing `results/<that commit>_postgres_small.json` and `..._sqlite_small.json` under
   the work directory.
3. `compare --strict-gate` against `results/fb642216_*` (this pull request against its base: report every
   `regression` line and why) and against `results/fc2cb009_*` (what the merge and your work changed). Save the
   outputs in scratch. A freshly built snapshot can be more compact than an older one, and a planner can then
   choose a different plan for an identical statement: two `glob` rows moved that way on the base. Where a row
   that holds no traversal moves, check whether the statement is byte-identical before you call it a regression.
4. Remove `results/fc2cb009_*` (superseded), regenerate `results.md` from every file left in `results/` with the
   in-tree `report`, and commit the new result files and the page.

## Report back (your final message)

Short sentences, one idea each. (1) Part A: how each conflict was resolved and what this pull request had to
rebuild on the new base. (2) For each finding and minor of part B: fixed, partly, or not; the commit; the test
(name, and its failing output before the fix in one line); what changed and whether it added or removed code;
the count before and after. (3) What you did not fix and the options. (4) Part C's table and answer. (5) The
compare summaries and every regression line against the base. (6) `git diff --shortstat e10c263e..HEAD -- src
crates tests`. (7) The checks you ran, per engine and Postgres version, and what you did not run. (8) Anything
that surprised you or that the review got wrong. Report a failed or skipped step plainly.
