# Brief: rebuild pull request 139 of `claygendron/vfs` as the smaller walk change

You are the one builder of this work. You have the machine to yourself (4 cores, 15 GiB). Work only in the checkout
`/tmp/claude-0/s/369549116152/scratchpad/wt/pr139` (branch `perf/arch-2-recursive-cte-traverse`, head `3d207ccd`,
clean). Commit there as you go, small commits with a subject in words. **Never push, never fetch, never rebase,
never amend a commit that is not yours.** Do not touch any other checkout except to read or to run the base.

## What was decided, and why

The branch added one `WITH RECURSIVE` statement for `traverse` and covering indexes on `vfs_edges`. Two reviews
found it wrong or far dearer than the level-by-level walk (`frontier_walk`): past one hop it lost by up to 2,600
times; at one hop, which is the default call (`depth` 1, `limit` 128), it read up to 137 times the walk's blocks on
Postgres, read `vfs_entries` whole on Postgres 17 to 19, and its indexes doubled the write-ahead log of every edge
write. The owner has ruled: **remove the statement and the indexes, and win the round trips inside the walk.**
Simplicity and maintainability weigh as much as the counts. Do not fit the code to a benchmark row.

Read first, in full:
- `AGENTS.md` at the checkout root (tests first; count operations, never a clock; imports at the top; comments of
  at most 2 lines; no spec or review named in code comments or docstrings; every shell command gets a timeout of
  about twice your estimate; `assert` narrows, never validates; file organization).
- The spec you build: `agents/2026-12-17-a-traversal-sends-fewer-statements-and-ships-what-it-shows/spec.md`.
- The review record: `agents/2026-12-16-google-drive-scale-performance/reviews/2026-12-17-code-review-one-hop-traversal.md`
  and its scripts under `reviews/repro/rev139b/` (reuse `diff_judge.py`, `perf_build.py`, `perf_measure.py`,
  `perf_sqlite.py`, `plans_all.py` for your own before and after; copy them to your scratch directory first).
- `context/standards/how-we-code.md` and `context/standards/testing.md`.

The base is `e10c263e`; a built checkout of it is `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138` (its head
`1b55afef` differs from `e10c263e` only under `agents/`). Never edit it.

## Part 1: the subtraction (do this first, as its own commit or commits)

Make `src`, `crates` and `tests` equal to the base again:
- `src/vfs/storage/backends/database/traverse.py`: the section "Recursive CTE traversal", its call in
  `traverse_rows`, the constants `_CTE_*`, the imports only it used, and the module docstring's account of it.
- `src/vfs/models/rows.py`: the two adjacency indexes back to `(source_id, edge_type)` and
  `(target_id, edge_type)`, the docstring paragraph removed, `SCHEMA_FORMAT_VERSION` back to 42.
- The six test files the branch changed (`tests/models/test_rows.py`, `tests/storage/database/test_reads.py`,
  `tests/storage/database/test_traverse.py`, `tests/storage/database/test_versions.py`,
  `tests/storage/test_conformance.py`, `tests/support/cursor_contract.py`).
- These eight files are clean in `git status`, so `git checkout e10c263e -- <file>` is the allowed and simplest way.
  After it, `git diff e10c263e -- src crates tests` must print nothing. If you believe one of the branch's added
  tests pins a behaviour of the walk that the base has no test for, bring that one test back in Part 2 with a
  line in your report saying which behaviour; do not bring back a test that compared the walk with itself or
  that existed to reach the statement.
- `agents/2026-12-16-google-drive-scale-performance/results/1d572faa_{postgres,sqlite}_small.json` measured the
  removed statement at schema 43: remove them (`git rm`). Regenerate `results.md` at the end, not now.
- The extension does not need rebuilding (no Rust changed). Run nothing that rebuilds it.
- Check: `uv run --no-sync ruff check src/ tests/`, `uv run --no-sync ruff format --check src/ tests/`,
  `uv run --no-sync ty check src/ tests/`, `tests/models/test_rows.py`, `tests/storage/database/test_traverse.py`,
  `tests/storage/database/test_versions.py` on SQLite, and the traversal classes of
  `tests/storage/test_conformance.py` on Postgres 16.

## Part 2: the walk change, tests first

Before any change, measure the base walk (it is now your head) so you have a "before": the default call
(`depth` 1, `limit` 128) and depths 2 and 3, `outbound`, `inbound`, `neighborhood`, at a leaf, at a node of about 10
neighbours, at a node of 1,000 and at a node of 100,000 edges, for the system actor and for callers of 250 and
10,000 grants: statements, round trips, bytes sent and received, blocks (Postgres 16) and VM steps (SQLite). The
reviewer's scripts do this; keep the outputs in your scratch directory.

Build the spec's decisions in this order. Each is its own commit, and each starts with a test seen failing:

1. **Decision 1, one hop statement a level for both directions.** For walks that follow both directions, the two
   directions' hop statements go as one statement under `UNION ALL`, each arm carrying its direction. The view's
   filter must be applied exactly as today to each arm (`view.filter_rows(stmt, include_directories=True)` may
   return several statements and a `road_folded` flag: read how `hop` uses them and keep every case, including
   the generic floor without a range source, which may keep today's statements). The chunk budget must hold
   under asyncpg's 32,767 and SQLite's 32,766 binds with both arms in one statement. `meet` uses the same hop:
   it gains too, and its answer must not move.
   - Then prove the planner treats the two arms as it treats the two statements: `EXPLAIN (ANALYZE, BUFFERS)` on
     Postgres 16, 17, 18 and 19 (ports 15416 to 15419) with statistics gathered and absent, and
     `EXPLAIN QUERY PLAN` on SQLite. Blocks must not rise against the two statements. If on any version the
     `UNION ALL` reads materially more than the two statements, stop, do not ship decision 1 on that engine,
     and report the plans.
2. **Decision 2, the induced-edge fetch filters the far endpoint in SQL**, and sends both directions as one
   statement. Mind the binds (the kept set appears on both sides: use the dialect's one-array bind where the
   profile has it, chunk on both terms otherwise, and keep the statement count bounded by the chunk budget,
   never by the product of two chunkings if that can be avoided; say what you chose and why). Mind that
   `kept` can be large (a walk with no limit): bytes sent must not grow past what today's fetch sends by more
   than the kept list once. Measure bytes both ways at the leaf beside a much-linked neighbour (79,675 bytes
   received today) and at the hub.
3. **Decision 6, the probe.** Read the plan of the hop from the benchmark's hub on Postgres 16 to 19 and say why it
   reads `vfs_entries` whole (the statement, the statistics, or the snapshot). Fix it only if the fix is a small
   change to the hop statement that holds on all four versions and does not cost an ordinary node; otherwise
   report it and leave it.
4. **Decision 3, the cut at `limit` in the last hop's statement.** This is the risky one. First write down, in
   your report, the exact rule by which `frontier_walk` and `observe` cut today (order `(depth, path)`, what
   `more` and `nodes_found` or their equivalents report, and how hidden directories on a road, confirmed after
   the hop by `view.road`, and rows the statement admits but `view.holds` refuses, enter the count). A cut in
   SQL is exact only if every row the statement returns before the cut survives the Python checks, or the cut
   carries a margin and a fallback. Spike it. **Build it only if** the answer provably equals today's for every
   caller (the reviewer's judge must show 0 differences on at least 1,000 random calls an engine, with trashed
   neighbours, hidden neighbours and road directories at the cut level), a counted test shows the rows fetched
   follow `limit` and not the node's degree, and the change is small (aim under about 60 source lines). If any
   of the three fails, do not build it: leave decisions 1 and 2 standing, and write in the spec's "Not checked"
   and in your report exactly what stopped it. A smaller honest variant is acceptable if you can prove it
   (for example: cut only for callers whose view is whole, where no Python check can drop a row), and must be
   named as such.
5. **Decision 7, the default-call front in the benchmark.** In
   `agents/2026-12-16-google-drive-scale-performance/bench/` (`workloads.py` lists workloads as data; read
   `bench/README.md`): add the default traversal rows the spec names, with a test under `bench/tests` written
   first. The snapshot is the base's (schema 42 again), so do not rebuild snapshots unless the corpus must gain
   a node; prefer nodes the corpus already holds (the hub, a star leaf, an ordinary file).

Decision 4 (indexes stay the base's) and decision 5 (no single statement) are Part 1.

Tests the spec names, at the layer the behaviour lives, counted with the statement spy the suite already has
(`tests/support/statements.py`), on SQLite and on the Postgres conformance leg:
- the default `neighborhood` call is 3 statements, a `neighborhood` walk of depth 3 is 5, `outbound` is no higher
  than the base (update the existing counted pins such as `TestVidCost` in `test_reads.py` to the new, lower
  figures; a pin is never loosened);
- the induced fetch returns only edges whose two ends are shown (rows fetched);
- if decision 3 is built: at most `limit + 1` node rows fetched at a node of 2,000 neighbours;
- a parity or leak case with a trashed neighbour and a hidden directory on a road at the last level;
- no test reads a clock; no test is skipped by hand.

## Part 3: measure, record, check

- Re-measure everything from the "before" on the new head, both engines, and give a before/after table.
- Run the benchmark on the new head, both engines, scale `small`, with the harness's own commands
  (`bench/README.md`); write `results/<head>_{postgres,sqlite}_small.json`; to give the new default-call rows a
  base, also run the head's harness against the base's code (the README says the interpreter chosen decides
  which vfs is imported: use `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138/.venv/bin/python`) into your
  scratch directory, and say what you compared. Run `compare --strict-gate` of the head against
  `results/fb642216_{engine}_small.json` and report every line that fails, with its cause. Do not add or change
  an entry of `bench/accepted.py`. Regenerate `results.md` with the report command.
- Update the spec: state line of its first paragraph, a "## What was built" section with the figures (one line
  per paragraph, objective and impersonal: no "I", "we", "you", no person, no mention of a human, a developer
  or an agent), and "Not checked" kept honest. Do not edit the review record.
- Update the module docstring of `traverse.py` and the docstrings of the functions you change so each claim is
  true (the base docstring says how many statements a walk sends: make it right).
- Final checks: `ruff check`, `ruff format --check`, `ty check` on `src/ tests/`; `tests/lint`; the touched test
  files on SQLite; the traversal classes of the conformance file and `test_rows` on Postgres 16, 17, 18, 19;
  coverage of `traverse.py` at 100% with no server
  (`uv run --no-sync pytest tests/storage -n 2 -p no:cacheprovider --cov=vfs.storage.backends.database.traverse --cov-report=term-missing -q`
  or the narrower set that reaches it). Do not run the whole suite, `scripts/ci.sh` or `scripts/docs.sh`.
- `git status` clean at the end; every change committed; nothing pushed.

## Running things

- `cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr139 && uv run --no-sync python <script>` or
  `uv run --no-sync pytest <files or -k expr> -n 0 -p no:cacheprovider` (at most 2 workers). Never run `uv sync`
  or `cargo build`. The base runs the same way in its own checkout.
- Scratch files only under `/tmp/claude-0/s/369549116152/scratchpad/agents/walk139/` (create it). Back up a file
  there before any restore-shaped git command touches it while it holds uncommitted work.
- Servers: Postgres 16.16 with pgvector 0.8.1 at `postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs` (superuser
  `vfs`, password `vfs`; if down: `pg_ctlcluster 16 main start`; always `PGPASSWORD=vfs` for `psql`/`createdb`).
  Postgres 17, 18, 19 in Docker containers at ports 15417, 15418, 15419, same role, database `vfs` (tmpfs; if a
  container is down: `docker compose -f /home/user/vfs/docker/compose.test.yml up -d --wait postgres17 postgres18
  postgres`; do not remove them). The engine test legs read `VFS_TEST_POSTGRES_URL`. Create only databases or
  schemas named `walk139_<something>` and drop them when done. Do not drop `vfs_bench_tpl_*`.
- Benchmark environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`.
- Stop only processes you started. Leave nothing running. Post nothing to GitHub.
- Commit messages: a subject in words that names the change, a body that says why; no model name.

## What to return (your final message)

1. The commits, in order, one line each.
2. Part 1: the output of `git diff --stat e10c263e -- src crates tests` after the subtraction (empty), and any test
   brought back, with the behaviour it pins.
3. For each of decisions 1, 2, 3, 6 and 7: built or not; the test seen failing first; the lines changed; and, where
   not built, exactly what stopped it.
4. The before/after table (statements, round trips, bytes each way, blocks or steps), both engines, and the plans
   on Postgres 16 to 19 for the two-arm hop.
5. The strict gate's result on both engines, each failing line with its cause.
6. The checks you ran with their counts, and the checks you did not run.
7. Anything you saw and did not fix, each with the facts that show it.

Under about 1,500 words. Short sentences, one idea each.
