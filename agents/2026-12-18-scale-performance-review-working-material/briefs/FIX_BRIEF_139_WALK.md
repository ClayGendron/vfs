# Brief: the fixes the review of pull request 139's rebuild asked for

You are the one fixer. You have the machine to yourself. Work only in the checkout
`/tmp/claude-0/s/369549116152/scratchpad/wt/pr139` (branch `perf/arch-2-recursive-cte-traverse`, head `687c3837`,
clean). Commit there, small commits with a subject in words and a body that says why. **Never push, fetch, rebase,
or amend a commit that is not yours.** Read `AGENTS.md` at the checkout root first (tests first; counts, never a
clock; comments of at most 2 lines; no spec or review named in code comments or docstrings; every shell command
gets a timeout of about twice your estimate).

The change under repair: `git diff e10c263e..687c3837 -- src crates tests` (the walk sends both directions of a
level as one `UNION ALL` hop statement; the induced-edge fetch filters both endpoints in SQL). An independent
review found it correct and without a leak (4,500 judged calls, 0 differences) and said it lands with the small
changes below. **Keep behaviour exactly as it is.** Change no statement the walk sends. Do not refactor
`arms_together` or touch `backend.py`.

## The fixes, in order

1. **A test that holds the generic floor to one statement per direction** (`traverse.py`, `arms_together`, the
   `site.profile.range_source is None` term). The review's mutant that drops this term passes all 232 pinning
   tests: on the generic floor every clause of both arms would be unioned into one statement. Write a counted
   test at the layer the behaviour lives (the suite already builds a generic-floor profile in
   `tests/storage/database/test_traverse.py`, see
   `test_traverse_hop_deducts_visibility_binds_under_multi_subject_and_generic_floor` and the reviewer's
   `/tmp/claude-0/s/369549116152/scratchpad/agents/rev139c/judge_generic.py`): a walk that follows both
   directions on the generic floor sends one hop statement per direction per clause, never a union, and the
   answer is the walk's. Prove the test: apply the mutant to a **copy** of the package
   (`cp -r src/vfs <scratch>/mut/vfs`, put `<scratch>/mut` first on `PYTHONPATH`), see the test fail there,
   and see it pass on the real tree. Never mutate the checkout.
2. **A test that holds the induced fetch inside the bind cap with a type list** (`induced_edges`, the `types +`
   term of `types + len(near_ids) + len(far_ids) <= site.membership_budget`). The mutant that drops `types`
   passes every test. Write a compile-level test in the manner of
   `test_both_arms_of_a_full_chunk_fit_the_engines_binds`: at the edge of the budget, with `edge_types` and
   `edge_types_not`, for one direction and for two, the single statement compiles within 32,766 binds on
   SQLite and 32,767 on PostgreSQL, and one id more takes the chunked statements. If `induced_edges` cannot be
   tested at compile level without a session, extract nothing: use the suite's statement recorder with a
   small forced budget instead (the suite forces budgets in places; the reviewer's `judge.py` shows how).
   Prove it against the mutant in a copy, as above.
3. **The `hop` docstring** says "Both directions of a chunk go as one statement, so a level is one round trip."
   That is false when the frontier spans more than one chunk and when a hidden directory must be confirmed by
   the road probe. Say what is true in the same number of lines or fewer.
4. **A comment at the Python check against `kept` in `induced_edges`** (`if edge.source_id in kept and
   edge.target_id in kept`): on the single-statement path SQL has already filtered both ends; the check is what
   judges the far end on the chunked path, and it bounds what the walk holds. One or two lines, no more. If the
   function's docstring already says exactly this, add nothing and say so in your report.
5. **A benchmark row for the case this change fixes**: the default `neighborhood` call from a leaf beside a
   much-linked node (the walk used to receive every edge of the neighbour: 79,675 bytes against about 600).
   In `agents/2026-12-16-google-drive-scale-performance/bench/` (`workloads.py`, the front `default`; read
   `bench/README.md` and `bench/tests/test_workloads.py`): add the row, as the system actor and as the region's
   reader if the corpus has such a leaf (a neighbour of the hub is one); test first under `bench/tests`. Do
   not rebuild snapshots; use nodes the corpus already holds. If the corpus holds no such node without a
   rebuild, do not add the row and say so.
6. **Re-run the benchmark on the final head**, both engines, scale `small`, with the harness's own commands from
   the work directory (`bench/README.md`; environment below), into
   `results/<final code head>_{postgres,sqlite}_small.json`. The final code head is the last commit that
   changes `src` or `bench`; if your commits change only tests, docstrings, comments and the workload list,
   name the files by that commit and `git rm` the `364dd6c6_*` pair they replace. Run
   `compare --strict-gate` against `results/fb642216_{engine}_small.json` on both engines and report every
   failing line (11 `largest_flight_*` lines are expected on PostgreSQL; say if the set changed). Regenerate
   `results.md` with the report command. **Do not add or change an entry of `bench/accepted.py`.**
7. **The spec** `agents/2026-12-17-a-traversal-sends-fewer-statements-and-ships-what-it-shows/spec.md`: update only
   the figures and the head named in "What was built" that your re-run changes, and the sentence that lists
   the counted tests. One line per paragraph; objective and impersonal (no "I", "we", "you", no person, no
   mention of a human, a developer or an agent). Leave its other sections alone; they are edited after you.

## Checks before you finish

- `uv run --no-sync ruff check src/ tests/` and `ruff format --check src/ tests/` and `ty check src/ tests/`;
  ruff on the `bench` directory as the builder did.
- `tests/lint` (57), the bench tests, `tests/storage/database/test_traverse.py` and the traversal classes of
  `tests/storage/test_conformance.py` on SQLite; the same two on PostgreSQL 16; the traversal classes on 17, 18, 19.
- `traverse.py` still 100% covered with no server. Use the full-package coverage switch, not a single module:
  `uv run --no-sync pytest tests/storage/database/test_traverse.py tests/storage/test_conformance.py -n 2 -p no:cacheprovider --cov=vfs --cov-report=term-missing -q`
  and read the `traverse.py` line (a `--cov=<one module>` run makes two `test_embed` cases fail on the base as
  well, through a double import of numpy by pgvector; that is not yours to fix).
- Do not run the whole suite, `scripts/ci.sh` or `scripts/docs.sh`.
- `git status` clean at the end; every change committed; nothing pushed.

## Running things

- `cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr139 && uv run --no-sync python <script>` or
  `uv run --no-sync pytest <files or -k expr> -n 0 -p no:cacheprovider` (at most 2 workers). Never `uv sync` or
  `cargo build`.
- Scratch files only under `/tmp/claude-0/s/369549116152/scratchpad/agents/fix139w/` (create it).
- Servers: PostgreSQL 16.16 at `postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs` (superuser `vfs`, password `vfs`;
  if down: `pg_ctlcluster 16 main start`; always `PGPASSWORD=vfs`). PostgreSQL 17, 18, 19 in Docker containers at
  ports 15417, 15418, 15419, same role, database `vfs` (if the daemon or a container is down: start `dockerd`
  if needed, then `docker compose -f /home/user/vfs/docker/compose.test.yml up -d --wait postgres17 postgres18
  postgres`; do not remove them). The engine test legs read `VFS_TEST_POSTGRES_URL`. Create only databases or
  schemas named `fix139w_<something>` and drop them when done. Do not drop `vfs_bench_tpl_*`.
- Benchmark environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`. The machine restarted once today: if a
  snapshot or template database the harness needs is missing, say so before rebuilding anything, and rebuild
  only with the harness's `build` command.
- Stop only processes you started (a `dockerd` you had to start may stay up; say so). Post nothing to GitHub.
  Commit messages carry no model name.

## What to return (your final message)

1. The commits, one line each.
2. For fixes 1 and 2: the test's name, the output showing it fails on the mutant copy and passes on the tree.
3. Fixes 3, 4, 5: what changed, in one line each; for 5, the row's counts on both engines.
4. The strict gate on both engines: every failing line.
5. The checks with their counts, and anything you did not run.
6. Anything you saw and did not fix.

Under about 700 words. Short sentences.
