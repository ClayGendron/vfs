# Brief: bring pull request 138 of `claygendron/vfs` onto its repaired base, then repair it, tests first

You are the one builder of this job and you have the machine to yourself (4 cores, 15 GiB). Pull request 138
(`perf/arch-1-grant-materialization`, schema 41 -> 42) stores a heavy caller's grant spans in database tables so a
read joins them where it used to bind the caller's grant list into every statement. It sits on pull request 137
(`perf/google-drive-scale-performance`), which has since been repaired and pushed. Your job has three parts: (A)
merge the repaired base into this branch, (B) fix this pull request's review findings, each with a test written and
seen failing first, (C) return the facts the owner needs to decide whether a simpler design should replace this
one. You do not push; the work is reviewed after you finish.

## The standard you are held to

The owner wants high performance AND a simple, maintainable design, and has warned against "overfitting to the
benchmark". So:

- **Subtract before you add.** A fix that removes code beats one that adds a mechanism. If a finding can only be
  fixed with a new table, a new cache, a new background task or more than about 80 lines of source, do NOT build
  it: write down what you found and the options, and move on.
- **Fix the cause, not the number.** Never move a threshold so that a benchmark rung goes green. A constant you
  add or change needs a reason that holds at every size. Never loosen a test pin, never skip a test, never add an
  entry to the benchmark's `accepted.py`, never edit the benchmark harness.
- **Every statement and every transaction stays bounded.** No `IN` list, bulk insert, delete or single transaction
  may grow without bound with the corpus, the batch, a caller's grants or a group's size; chunk by the declared
  budgets (`membership_budget`, `chunked()`, `rows_per_statement`; `AGENTS.md`, "Production posture"). A lock other
  callers need is held for the length of a commit, never for a sweep's or a batch's body (`AGENTS.md`, "Per lock").
- **Both engines.** SQLite and Postgres both get the fix and a test, unless the defect exists on one only.

## Where

- Worktree and branch: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138`, local branch
  `perf/arch-1-grant-materialization` at `39e0e731`, tracking `origin`. Commit there. NEVER push, rebase, amend a
  pushed commit, or touch another worktree or `/home/user/vfs`.
- The repaired base: `origin/perf/google-drive-scale-performance` at `9b75c253` (code head `7e3d8c75`); a built
  checkout of it is `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137` (read-only for you). `dev` is
  `/tmp/claude-0/s/369549116152/scratchpad/wt/dev` (`29591618`).
- Read first: `AGENTS.md` at the worktree root (all of it), then `context/standards/how-we-code.md` and
  `context/standards/testing.md` where a question of pattern comes up.
- After the merge the tree holds the work directory `agents/2026-12-16-google-drive-scale-performance/`:
  - `reviews/2026-12-16-code-review.md`, section "Second change": this pull request's findings, each with its
    reproduction script under `reviews/repro/` (`matsec138`, `matscale138`, `lead`; the scripts hold absolute paths
    and database names of the review's scratch tree; adapt copies under your scratch directory).
  - `reviews/2026-12-17-code-review-repair-of-the-first-change.md`: what the base's repair removed and why. Read it
    before you resolve a conflict.
  - `bench/README.md`: the benchmark. Committed result files: `results/7e3d8c75_*` (the repaired base),
    `results/39e0e731_*` (this pull request before your work), `results/29591618_*` (`dev`).
- Postgres 16.16 with pgvector 0.8.1 at `127.0.0.1:15416`, role `vfs` / password `vfs`, superuser. If it is down,
  `pg_ctlcluster 16 main start`. Create your own databases named `fix138_*` (with `CREATE EXTENSION vector`) and
  drop them when done. Never touch `vfs_bench_tpl_*`. The engine test legs read `VFS_TEST_POSTGRES_URL`.
- Scratch: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix138/` only.

## Part A: merge the repaired base

`git merge origin/perf/google-drive-scale-performance` (a merge commit; never a rebase). A dry run shows conflicts in
six files:

- `agents/2026-12-16-google-drive-scale-performance/bench/corpus.py` and `bench/meter.py`: this branch carries an
  older benchmark in the same directory. Take the base's version of the whole work directory. If this branch's old
  files hold a workload about materialization that the new harness lacks, name it in your report; do not port it.
- `src/vfs/storage/backends/database/ranges.py`, `rights.py`, `tests/storage/database/test_rights.py`,
  `test_vector_leg.py`: resolve so that every decision of the base's repair holds on this branch, and the
  materialization still works. The repair's decisions: planner settings are scoped to the transaction
  (`range_settings`, one `set_config(..., true)` statement) and nothing is set per connection; `visible_span_entries`
  is gone and `Visibility.entries()` returns `visible_entries`; glob judges candidates in application code and
  sends no rights predicate; search candidate lists travel in slices of the budget; `write_vectors` is one
  executemany; the vector leg joins the fenced visible set once on SQLite and sends one statement per visibility
  clause on Postgres; the visibility clauses are built only where a leg reads them and kept on the view; the
  visible-corpus aggregate is driven from the visible set. Where this pull request built on something the repair
  removed, rebuild this pull request's part on what the repair left, in the smallest way.
- Rust changed in the base (the term interner's hash): after the merge run
  `uv sync --all-extras --group dev --reinstall-package vfs-py` in the worktree (about 5 minutes) and
  `cargo test -p vfs-core`.
- Then get green: the test files this pull request and the repair touched (`git diff --stat 29591618..HEAD -- tests`
  lists them), on SQLite and on Postgres, at most 3 workers; `uv run ruff check src/ tests/`,
  `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`. Commit the merge when it is green, or
  commit the merge and then the fixes that make it green, each named in words.
- Then run the benchmark once on the merged head, both engines (`--fronts all`; schema 42 snapshots exist under
  `VFS_BENCH_SNAPSHOT_DIR`), to scratch, and `compare --strict-gate` against `results/7e3d8c75_*`. This is your
  "before" for part B and it answers one question for the lead: **with materialization on top of the repaired
  base, how many statements does a Postgres vector search send at 1, 10, 100, 1,000 and 10,000 grants, and does
  any search write temp blocks?** (Before the base's repair this pull request sent 17 statements at every rung.)
  If the merge leaves the Postgres vector leg sending one statement per clause for a materialized caller, find the
  smallest way for a materialized caller's vector read to join its stored spans in one bounded statement that does
  not sort every chunk; if that is more than about 80 lines, report and leave it.

## Part B: the findings (a direction each, not an order; a simpler true fix wins)

1. **The stale-row sweep deletes current rows** (`rights_materialization.py`, `sweep_stale_caller_spans`). The inner
   subquery is not correlated: the compiled statement reads `FROM vfs_principal_closure, vfs_rights_span_state`.
   Reproduction: `repro/lead/sweep_sql.py`, `repro/matscale138/p8_sweep_overreach.py` (two materialized callers
   before a rebuild, one after). A correctness bug: test first (two current callers survive a sweep; a stale one
   does not), on both engines.
2. **Production code detects whether a test replaced a function** (`rights.py`, near line 588:
   `folded = read_revision is _DEFAULT_READ_REVISION and _grant_rows is _DEFAULT_GRANT_ROWS`). The folded path is
   the one production runs, and no test reaches its torn-compile check (a mutant with `closed = opened` after the
   cold fetch passes 184 tests). Remove the identity check: one path, the production one, which tests drive through
   a seam that does not change which code runs. Then a test that kills the mutant.
3. **`ls` for a materialized caller reads work in proportion to the caller's grants** (found by the benchmark, not
   in the review): Postgres `ladder_ls_g*_warm` reads 26 blocks at every rung on the base and 634 / 3,570 / 30,614
   blocks at 100 / 1,000 / 10,000 grants here; SQLite 900 -> 51,600 VM steps; `ladder_glob` and
   `shapes_ls_page_narrow_member` (46 -> 3,589 blocks) the same. Listing one directory must seek the caller's spans
   that cover that directory, not read the caller's whole span set. Find the statement and the missing seek (an
   index order, a join order, a predicate that is not sargable). Test: a counted one (rows visited, VM steps or
   statement shape at two grant counts), no clock.
4. **A grant to a group rewrites every member's rows, and the cleanup is one transaction** (`materialize_caller`,
   `sweep_stale_caller_spans`, `engine.py` near lines 438-499). Measured: 20 members went from 40,000 to 80,040
   span rows on one group grant; benchmark `group_grant_then_20_members` writes 5,709,164 WAL bytes and reads
   118,595 blocks here against 679 and 1,457 on the base; a sweep of 733,000 rows held the SQLite writer for 30.3 s
   and a concurrent write failed after 20.5 s. In this pass: make the sweep and the materializing write bounded
   (slices by a declared budget, each slice its own short transaction, the state row still written last so a torn
   materialization is never read), and report what the amplification is after that. Do NOT redesign the tables
   here; part C asks for the facts.
5. **On SQLite the background writer starves callers** (`engine.py:438-499`; `repro/matscale138/p2_sqlite_contend.py`:
   write p99 from 92 ms to 1,579 ms, a batch from 178 writes in 8 s to 16 in 12 s). After fix 4's bounded
   transactions, measure again with the reproduction (counts of writes completed, not a clock assertion in a test).
   If callers still starve, say what remains and the options; a pause between slices is a tuning knob, not a fix,
   unless the count shows it is one.
6. **The queue holds whole resolutions and drops errors silently** (`engine.py`, `request_rights_materialization`,
   `_materialize_rights_loop`): 256 entries of 1.34 MB is up to 343 MB, and the loop catches two exception types
   with `continue` and no log. Queue what identifies the work (the caller and its stamp), resolve at drain time or
   keep one bounded thing; log every dropped error once at `WARNING` with the caller's id. Tests: the queue's
   retained size is bounded by entries of a small fixed shape; an error in the loop is logged and the loop goes on.
7. **The SQLite owner skip scan does not skip** (`repro/matscale138/p18_sqlite_skip.py`: 1,802,000 steps for 5
   rows). Find why; fix if it is a join order or an index the statement should already use. The composite owner
   index is 15.5 times larger than the one it replaced (7.2 MB to 109 MB at 1,000,000 rows): say whether the
   skip scan needs it once it works.

Minor, each a few lines, fix where the fix is a restore or a test: an extra closure row is trusted and never
repaired (a mutant of closure completeness survived 201 tests: add the test that kills it); `remove_member` went
from 8 to 14 round trips inside the admin lock (find the six, remove what is not needed inside the lock);
several pins were loosened from equality to a bound (list each with its before and after; restore equality where
the count is deterministic); `tests/support/statements.py` now drops the background statements from every count
(make the exclusion explicit per test that needs it, or say why global is right); the threshold
`SPAN_MATERIALIZE_THRESHOLD = 32` is unmeasured (report the counts either side of it for `ls`, `grep` and a search
on both engines; change nothing unless a count shows the threshold is wrong at every size).

## Part C: the facts for a design decision (report only; build nothing)

The present design is a cache in the database: rows per caller, written lazily by a background task after a
threshold, stamped, queued, swept. The lead's question for the owner is whether a simpler design reaches most of
the gain: **rows per principal (a user or a group), written in the same transaction as the grant, revoke or
membership change, and joined to the caller through `vfs_principal_closure` at read time** — no stamp, no queue,
no background writer, no sweep, and a group grant writes one principal's rows. Rights changes are a person's act
a few times a day; reads are 150,000 a day. Answer from the code, in at most 300 words:
- What does a caller's `Resolution` hold that rows per principal could not express (merged spans across principals,
  holes, the owner's road, per-rung levels, `keeps_folders`, the everyone level)? For each: can a join express it?
- What would a read statement look like, and what would it cost against the present one (a semi-join through the
  closure, duplicates across principals)?
- Which of this pull request's files, tables and tests would go, and about how many lines?
- What would get worse (the size of one grant's transaction, a principal with 100,000 grants, plan stability)?

## How to work

- Before you start: `git fetch origin`, then say in one line where `origin/dev`, `origin/main`, the base and the
  branch stand.
- **Tests first.** For each finding: write the test at the layer the behaviour lives, run it, see it fail for the
  right reason, then fix, then see it pass. Tests count operations (statements, binds, rows, plan node names, VM
  steps, log records), never elapsed time. Keep the failing output for your report.
- This is a uv project: `uv run ...` from the worktree root. Every shell command gets a timeout of about twice a
  stated estimate; a timeout that fires is a finding.
- Do not run the whole suite or `scripts/ci.sh` (the pull request's CI is the gate). Run the test files you
  touched and those covering the code you touched, on SQLite and on Postgres
  (`VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/fix138_tests`), at most 3 workers; then
  ruff check, ruff format --check and ty as above. All clean when you finish. CI holds 100% coverage: every line
  you add is exercised by a test, and no line you leave is unreachable.
- House rules that reviews enforce: imports at the top of the file; comments at most 2 lines; no spec or review
  numbers in code comments or docstrings; `assert` narrows and never validates; no numpy; the file layout in
  `AGENTS.md`. Never run `git checkout -- <file>`, `git restore` or `git stash`; undo an experiment from a backup
  copy in your scratch directory. To test a mutant, mutate a copy of the package in scratch, never the checkout.
- Anything you write under `agents/` is impersonal (no person, no "I", "we" or "you", no mention of an agent or a
  developer) and one line per paragraph.
- One commit per finding where you can. Commit messages end with the attribution lines your own session
  instructions give.

## Proof at the end

1. With all code committed, note the commit (`git rev-parse --short HEAD`) and run the benchmark on it, both
   engines, `--fronts all`, writing `results/<that commit>_postgres_small.json` and `..._sqlite_small.json` under
   the work directory. Environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
   `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
   `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`.
2. `compare --strict-gate` against `results/7e3d8c75_*` (this pull request against its repaired base: report every
   `regression` line that remains and why), against `results/39e0e731_*` (anything your work made worse than the
   pull request was) and against your part-A file (what part B changed). Save the outputs in scratch.
3. Remove `results/39e0e731_*` (superseded), regenerate `results.md` from every file left in `results/` with the
   in-tree `report`, and commit the new result files and the page.

## Report back (your final message)

Short sentences, one idea each. (1) Part A: how each conflict was resolved, what this pull request had to rebuild
on the repaired base, and the answer to the vector-statement question with its counts. (2) For each finding and
minor of part B: fixed, partly, or not; the commit; the test (name, and its failing output before the fix in one
line); what changed and whether it added or removed code; the count before and after. (3) What you did not fix and
the options. (4) Part C's answers. (5) The compare summaries and every regression line against the repaired base.
(6) `git diff --shortstat 39e0e731..HEAD -- src crates tests` and `git diff --shortstat 7e3d8c75..HEAD -- src
crates tests`. (7) The checks you ran. (8) Anything that surprised you or that the review got wrong.
