# Brief: repair pull request 137 of `claygendron/vfs`, tests first, by subtraction where subtraction works

You are the one builder of this job and you have the machine to yourself (4 cores, 15 GiB). An independent review
found nine major and several minor defects in this pull request. Your job is to fix them on its branch, each with
a test written and seen failing first, and to prove each fix with a count. You do not push; the work is reviewed
after you finish.

## The standard you are held to

The owner wants high performance AND a simple, maintainable design, and has warned against "overfitting to the
benchmark". So:

- **Subtract before you add.** For each finding, first ask what the pull request changed against `dev` that caused
  it, and whether undoing that one hunk (keeping the rest of the pull request's gains) fixes it. A fix that removes
  code or restores `dev`'s shape beats one that adds a mechanism. If a finding can only be fixed with a new
  mechanism of more than about 100 lines, a new table, a new cache or a new background task, do NOT build it: write
  down what you found and the options, and move on.
- **Fix the cause, not the number.** Never move a threshold so that a benchmark rung goes green (for example
  raising `_INLINE_OPEN_LIMIT` so that 10 grants pass while 100 still fail). A constant you add or change must have
  a reason that holds at every size. Never loosen a test pin, never skip a test, never add an entry to the
  benchmark's `accepted.py`.
- **Every statement stays bounded.** No `IN` list, array bind, bulk insert or single message may grow without
  bound with batch size or with the caller's grants; chunk by the declared budgets (`membership_budget`,
  `chunked()`; see `AGENTS.md`, "Production posture").
- **Both engines.** SQLite and Postgres both get the fix and a test, unless the defect exists on one only.

## Where

- Worktree and branch: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137`, branch
  `perf/google-drive-scale-performance`, tip `27123bae` (the pull request's code is as of `1bc11eba`; the commits
  after it added only the work directory under `agents/`). Commit there, one commit per finding where you can,
  each message naming the change in words. NEVER push, rebase, amend pushed commits, or touch another worktree or
  `/home/user/vfs`.
- `dev` for comparison: `/tmp/claude-0/s/369549116152/scratchpad/wt/dev` (`29591618`), or
  `git diff origin/dev..1bc11eba -- <path>` inside the worktree.
- Read first: `AGENTS.md` at the worktree root (all of it; it is the working agreement), then
  `context/standards/how-we-code.md` and `context/standards/testing.md` where a question of pattern comes up.
- The review: `agents/2026-12-16-google-drive-scale-performance/reviews/2026-12-16-code-review.md`, section "First
  change". Each finding names its `path:line` and its reproduction script under `reviews/repro/` (the scripts hold
  absolute paths and database names of the review's scratch tree; adapt a copy under your scratch directory).
- The benchmark: `agents/2026-12-16-google-drive-scale-performance/bench/README.md`. Its top section re-measures
  one finding in seconds. Environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`. Snapshots for schema 41 exist; reuse them.
  Committed result files: `results/29591618_*` (`dev`) and `results/1bc11eba_*` (this pull request before your work).
- Postgres 16.16 with pgvector 0.8.1 is at `127.0.0.1:15416`, role `vfs` / password `vfs`, superuser. If it is
  down, `pg_ctlcluster 16 main start`. Create your own databases named `fix137_*` (with `CREATE EXTENSION vector`)
  and drop them when done. Never touch `vfs_bench_tpl_*`. The engine test legs read `VFS_TEST_POSTGRES_URL`.
- Scratch: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix137/` only.

## The findings, with the direction the lead expects (a direction, not an order: if you find a simpler true fix, take it and say why)

1. **Ranked search scans every chunk and spills its sort for a caller with more than 8 grant ranges**
   (`search.py:656-659`, `ranges.py:222-271`, `_INLINE_OPEN_LIMIT = 8` at `ranges.py:214`). `dev` did not. Benchmark:
   `search_vector_spills_nothing_g*` and `search_lexical_spills_nothing_g*` are 0 on `dev` and 2,110 / up to 550
   temp blocks here; `ladder_search_vector_10_vs_1` engine work 1.44 on `dev`, 3.86 here. Find out which form of the
   grant predicate the planner cannot use past the limit and why the pull request introduced it; the fix must hold at
   10, 100, 1,000 and 10,000 grants, not at one rung.
2. **The term interner's hash has no finalizer, so chosen tokens collide** (`crates/vfs-core/src/lexical.rs:588-637`).
   Any caller who can write a file can make an index pass quadratic. Benchmark shape `hostile_tokens`: 0.85 to 1.03
   on `dev`, 1.69 to 1.97 here, bound 1.5. Expected: return to a hash an input cannot steer (what `dev` used, or a
   keyed or well-mixed one), with a Rust test that feeds the colliding tokens of the review's script and counts
   probes or buckets, never a clock. After any Rust edit: `uv sync --all-extras --group dev --reinstall-package vfs-py`
   in the worktree, and `cargo test -p vfs-core`.
3. **Planner settings moved from the transaction to the connection** (`dialects.py:565`, `core.py:387-400`). Behind a
   transaction-mode pooler they leak to other clients and are missing from vfs's own transactions after a
   reconnect; each new connection also costs 6 more round trips. Expected: settings that are scoped to the
   transaction again, as on `dev`, so that correctness does not depend on who else shares the connection. Count the
   round trips of a warm `stat` and of a fresh connection before and after (benchmark `fresh_stat`, `ladder_stat_*`):
   if transaction scope costs a round trip per call, see whether the setting can ride in a statement the call
   already sends; if it cannot, keep the correct form and report the cost. A test with a second client on one
   connection, or a counted statement test, pins it; pgbouncer is installed (`/usr/sbin/pgbouncer`, not running) if
   an executed pooler check is cheap, and it stays out of the test suite.
4. **The visible-set statement picks the wrong index** (`ranges.py:164-168`): 5,516,414 buffers at 800,000 entries
   against 59,692 on `dev`. Scale `small` cannot see it; use the review's `repro/rights137/explain_fence.py` at its
   size. Expected: the statement shape `dev` had, or a shape whose plan does not depend on a planner guess.
5. **Statements grow with the caller's grants and with the candidate set** (`ranges.py:234`, `237`, `449`;
   `lexical.py:574-580`). Two parts. (a) The search candidate list, chunked on `dev`, is now one array: restore a
   declared bound. (b) The grant list travels with every statement. `dev` also sends it for grep, search and
   traverse, so that part is older than this pull request and is a design question being written up separately: do
   NOT build a mechanism for it. But `glob` did not send it on `dev` (`ladder_glob_g01000_warm` bytes sent 386 on
   `dev`, 33,362 here): find out why glob now does and whether the old shape can return.
6. **On SQLite a glob with a literal prefix walks every child of the directory** (`reads.py:991-1000`): 600,800 VM
   steps against about 100. Benchmark `shapes_glob_prefix_wide` 700 → 60,800 steps, shape `wide_glob_prefix` 0.88 →
   40.53. Expected: the range seek `dev` had.
7. **A page of vectors is one statement** (`embed.py:389-392`): 4,096 rows at 1,536 dimensions is one 133.8 MB
   message, 401.8 MB of Python memory, 3,179 temp blocks, and the whole page fails under a statement timeout.
   Expected: bounded pages by a declared byte or row budget; the benchmark's `vector_page_write_4096x1536` shows
   temp blocks and the largest flight.
8. **The rights cache counts entries and bytes fill first** (`rights.py:181`): the entry cap rose from 1,024 to
   16,384 while the 64 MiB byte cap holds 22 to 48 callers of 1,000 grants; the weight under-counts by about 1.23
   times. Expected: one honest bound. If the raise bought nothing measurable, put the cap back; fix the weight if the
   fix is a few lines.
9. **The lexical statistics read lost its parallel plan** (2,265,024 rows, 4,284 ms against 829 ms on `dev`; the scan
   itself is older). Find the cause; it may be a planner setting of finding 3. Fix it only if the fix is a
   subtraction; otherwise report.

Minor, each a few lines, fix where the fix is a restore: the body-join guard that switches off at 255 covered
targets (`reads.py:1228-1250`); the ULID decoder no longer checks for 16 bytes; the filtered nearest-neighbour
prelude that has no effect (`search.py:725-733`, remove it or make it work); the pin loosened in
`test_statistics.py` (restore it); the glob pushdown that no test pins (a mutant survived 324 tests: add the test);
the Rust pool that takes every core (report only, unless a bound is one line). `_SCAN_YIELD_ROWS` 256 → 1,024: report
whether a count justifies it.

## How to work

- **Tests first.** For each finding: write the test at the layer the behaviour lives, run it, see it fail for the
  right reason, then fix, then see it pass. Tests count operations (statements issued, binds, rows, plan node
  names, probes), never elapsed time. Keep the failing output for your report.
- Before you start: `git fetch origin`, then say in one line where `origin/dev`, `origin/main` and the branch stand.
- This is a uv project: `uv run ...` from the worktree root. Every shell command gets a timeout of about twice a
  stated estimate; a timeout that fires is a finding.
- Do not run the whole suite or `scripts/ci.sh` (this machine is small; the pull request's CI is the gate). Run the
  test files you touched and those that cover the code you touched, on SQLite and, for database code, on Postgres
  (`VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/fix137_tests` or as `tests/conftest.py`
  expects), at most 3 workers; then `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`,
  `uv run ty check src/ tests/`, and `cargo test -p vfs-core` if Rust changed. All must be clean when you finish.
  The suite holds 100% coverage in CI: every line you add is exercised by a test.
- House rules that reviews enforce: imports at the top of the file; comments at most 2 lines; no spec or review
  numbers in code comments or docstrings; `assert` narrows and never validates; no numpy; follow the file layout
  in `AGENTS.md`. Never run `git checkout -- <file>`, `git restore` or `git stash`; to undo an experiment, restore
  from a backup copy in your scratch directory.
- Anything you write under `agents/` is impersonal (no person, no "I", "we" or "you", no mention of an agent or a
  developer) and one line per paragraph.
- Commit messages end with exactly these two lines:

Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01BD1pVJtQRfMMiDhZrskRfC

## Proof at the end

1. With all code committed, note the commit (`git rev-parse --short HEAD`) and run the benchmark on it, both
   engines, `--fronts all`, writing `results/<that commit>_postgres_small.json` and `..._sqlite_small.json`
   (about 8 minutes on Postgres, 6 on SQLite). Run from a frozen copy of the harness as its README and the earlier
   scripts in `/tmp/claude-0/s/369549116152/scratchpad/bench/v4/` do.
2. `compare --strict-gate results/29591618_<engine>_small.json results/<new>_<engine>_small.json` on both engines:
   this is the pull request against `dev`. Report every `regression` line that remains and why it remains. Also
   compare against `results/1bc11eba_*` and report regressions (anything your fixes made worse than the pull
   request was). Do not change the harness; if you believe a harness rule is wrong, report it.
3. Regenerate `results.md` with every file in `results/`, and commit the two new files and the page.

## Report back (your final message)

Short sentences, one idea each. (1) For each of the nine findings and each minor: fixed, partly, or not, with the
commit, the test that pins it (name and the failing output before the fix in one line), what the fix was and
whether it added or removed code, and the count before and after. (2) What you did not fix and the options you
see. (3) The two `compare` summaries. (4) `git diff --shortstat 1bc11eba..HEAD -- src crates tests`. (5) The checks
you ran and their results. (6) Anything that surprised you or that the review got wrong.
