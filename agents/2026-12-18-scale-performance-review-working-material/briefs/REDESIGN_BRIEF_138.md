# Brief: redesign pull request 138 of `claygendron/vfs` — a caller's grants are read from the grants table through the closure, not copied per caller

You are the one engineer on this job and you have the machine to yourself (4 cores, 15 GiB), so your counts are
quiet. The repository owner has decided that pull request 138 is to be redesigned, and asked for exactly this: one
agent, on a quiet machine, doing the redesign with **spikes and evaluations along the way, to make sure it is the
right design and that it is optimized for the right things**. You are trusted with the design. This brief gives
you the goal, the evidence so far, what "the right things" are, and where the work stops for a design check.

The work has two phases, and **you stop and hand back between them**:

- **Phase 1: spikes, evaluation, and a design memo.** No production code. Ends with your report.
- **Phase 2: build it, tests first, and prove it.** Starts only when the session lead answers your Phase 1 report
  (you will be resumed with your context intact).

## Why the redesign

vfs is governed data access for AI agents: every verb call is judged against row-level grants. Pull request 137
(the base) binds a caller's whole grant list into its statements, so a caller with 10,000 grants sends 660 KB per
`grep`. Pull request 138 fixed the bytes by copying each heavy caller's resolved grants into per-caller tables
(`vfs_rights_spans`, `vfs_rights_roads`, `vfs_rights_span_state`), keyed by a stamp, written by a background task
with a queue and a sweep. Two independent reviews found no leak, and found the cost in the mechanism:

- One grant to a group rewrites the stored rows of every stored member: 100 members holding 1,000 grants each is
  600,000 rows and 286 MB of WAL; a 1,000-person group is about 2.9 GB.
- Three separate defects on this stack were the same kind: a plan that flips with what the planner's statistics
  have seen (`ls` reading 21,000 blocks for 10 rows after every rights change; a lexical search scanning the whole
  corpus; a CI flake on SQLite before the statistics load).
- 1,471 source lines, three tables, a background writer, a queue, a stamp bit, a sweep, a threshold and two code
  paths per verb (stored and inline).

The reviewer's SQL prototype read the existing `vfs_grants` rows through `vfs_principal_closure` at read time and
served the same reads in the same order of blocks, with a group grant writing one row and nothing to rewrite,
queue, stamp or sweep. That is the direction the owner approved. It is a direction, not a finished design: the
prototype covered three statements on Postgres only, with one caller in two groups.

Read these first, in this order:

1. `AGENTS.md` at the worktree root (the working agreement; its "reference deployment" table and its "Per lock"
   rules are the filter every choice goes through), then `documentation/maintainers/how-we-work.md`,
   `context/standards/how-we-code.md`, `context/standards/testing.md`.
2. The review of the repair, which holds the evidence above:
   `/tmp/claude-0/s/369549116152/scratchpad/draft-2026-12-17-code-review-repair-of-the-stored-grants-change.md`,
   and the first review's "Second change" section in
   `agents/2026-12-16-google-drive-scale-performance/reviews/2026-12-16-code-review.md`.
3. The reviewer's prototype and probes (read-only; copy what you adapt):
   `/tmp/claude-0/s/369549116152/scratchpad/agents/rev138b/proto/` (`setup.sql`, `pp.sql`, `pp2.sql`, and the vector
   attempts `vec*.sql`), `sec/probe_a.py` (parity across every rights change and verb), `scale/b8.py` (group grant),
   `scale/b9.py` and `scale/plans/` (per-verb plans, stored against inline).
4. The code: `src/vfs/storage/backends/database/rights.py` (`Resolution`, `Visibility`, `RightsCache`,
   `_fetch_cold_rights`, `_revalidate`, the closure writers), `rights_materialization.py`, `ranges.py`,
   `listings.py`, `reads.py`, `engine.py`, `models/rows.py`, `dialects.py`; and the original spec
   `agents/2026-12-16-google-drive-scale-performance/specs/server-side-visible-set-and-grant-materialization.md`.

## What "the right things" are, in priority order

A choice that wins a lower line by losing a higher one is the wrong choice. Say which line each decision serves.

1. **Same answers, and no window.** Every verb returns what it returns today for every caller (system, anonymous,
   a named caller, a caller acting for several principals, an owner, callers under holes, postures, relabel marks,
   moved, trashed and restored files). A rights change is seen by the next statement; fail closed. A design that
   reads grants in the statement's own snapshot has no stale window at all, which is better than a stamp; keep that
   property if you can and say so if you cannot.
2. **A read costs in proportion to what it returns, and its plan does not depend on luck.** Not on the corpus, and
   as far as possible not on the caller's grant count or the number of other principals' grants. The plan must be
   the same before statistics exist, with stale statistics, with fresh statistics, under a generic and a custom
   plan, on Postgres 15 to 19 and on SQLite. Prefer statement shapes that leave the planner no bad choice (a
   correlated seek, a `LATERAL` over a keyed range, an index the predicate matches exactly) over shapes that need a
   hint or a setting; a hint is a second choice and a statistics refresh is not a fix.
3. **The ordinary caller first.** Most of the 150,000 verb calls a day come from callers with a handful of grants
   in a handful of groups. They must not get slower, send more, or take more round trips than on the base. The
   10,000-grant caller is the tail; serve it without taxing the centre.
4. **A remote Postgres.** Round trips and bytes on the wire count as much as blocks: the owner's stated concern is
   a deployment where the database is across a network. A warm verb call's statement count must not rise.
5. **A rights change costs what it changes.** One grant, one row, in the transaction that makes it, bounded at
   10,000 grants in a batch; no read waits on it; nothing proportional to group size or to the grantee's other
   grants.
6. **Simplicity is a result, not a slogan.** Count mechanisms: tables, background tasks, caches, thresholds,
   profile fields, code paths per verb, hints. One path for every caller beats a fast path and a slow path, unless
   the spikes show the ordinary caller pays for it. Lines deleted are a measure; so is what a new contributor must
   hold in their head.
7. **Both engines.** SQLite and Postgres are both product. SQLite has no `LATERAL`; the same verb results are
   required, the statement need not be the same.

The owner has warned explicitly against **overfitting to the benchmark**. The benchmark is an instrument. A number
that improves because of a special case that adds a mechanism is the failure this redesign exists to remove. Where
the benchmark is blind to what a design is worst at (for example a caller in many groups), measure it yourself
and say so; do not tune to the fronts that exist.

## Phase 1: the questions the spikes must answer

Spikes are SQL files and small scripts against synthetic data shaped by the reference deployment, and where a
question is about scale, at a corpus large enough that a wrong plan shows (the benchmark's `small` snapshot is
about 40,500 entries; build larger synthetic tables where needed, and reason to 10,000,000 files and 100,000,000
chunks from the plan's shape, not from a small-table timing). Measure blocks (`EXPLAIN (ANALYZE, BUFFERS)`),
SQLite VM steps or plan shape, statements, round trips and bytes sent. Never rank designs by seconds alone.

Vary what the benchmark does not: grants per principal (1, 10, 100, 1,000, 10,000); groups per caller (1, 5, 30,
200) with the grants split across them and nested two or three levels; grants nested inside each other within one
principal and across principals; the number of unrelated principals' grants beside the caller's (200,000 and
more); directory and single-file grants; levels.

Answer each of these with counts, and with the alternatives you rejected:

1. **Entry to grants (the filter direction).** Given candidate rows (a `grep` or `glob` page, a `stat`, a `read`),
   decide which the caller may see. Which shape seeks, per candidate, a bounded number of index entries whatever
   the caller holds, on both engines? Nested grants break "the greatest prefix below the path".
2. **Grants to entries (the enumerate direction).** `ls`, the visible set a lexical search counts, `traverse`:
   grants drive entries by index range. How is an entry under several overlapping grants, of one principal or of
   several of the caller's principals, counted once, without a sort or a hash that grows with the caller?
3. **Roads.** A directory on the way to a granted path is listable. What is the per-child cost, and does it grow
   with the caller's groups or with other principals' grants below the child?
4. **How the caller's principals reach the statement.** Joined from `vfs_principal_closure` in SQL, or bound as
   a list of ids. What does each cost a caller in 1, 30 and 200 groups, in bytes, seeks and plan stability?
5. **One path or two.** Can every caller, from one grant to 10,000, use the same statements with the ordinary
   caller no worse than the base? If not, what is the smallest honest split, and what decides it?
6. **What is left of the resolved rights in Python and of the rights cache.** Today a cold caller loads every
   grant into the application (`fresh_stat` at 10,000 grants sends 542 KB) and the cache holds it. If statements
   read grants themselves, what must still be resolved and cached, what can go, and does a warm `stat` keep its
   statement count? Do not shrink this by adding a round trip to the ordinary call.
7. **Ranked search.** The vector leg and the candidate fan still bind grants (19, 19, 20, 29, 122 statements at 1,
   10, 100, 1,000, 10,000 grants, as on the base). The reviewer found no join shape that keeps a bounded sort at
   10,000 grants. Is there one with grants read through the closure? If not, say so and leave the fan alone: this
   is a question, not a requirement.
8. **The grants table itself.** Is `uq_vfs_grants_key (principal_id, path_prefix)` the index every read above
   needs, and does `level` need to ride in it? What does a 10,000-grant batch write cost before and after?
9. **Raw grants or a normalized table.** Only if raw grant rows cannot answer 1 to 3 bounded: would rows per
   principal written in the grant's own transaction (disjoint spans, roads) do it, and what would that cost a
   rights change? The default is no new table.
10. **Plan robustness.** For each statement you would ship: the plan with no statistics, stale statistics, fresh
    statistics, and under `plan_cache_mode` generic and custom, and the SQLite plan before and after the
    statistics load. One plan per statement, or say what pins it.

Then compare the candidate design end to end against two baselines, on the verbs pull request 138 touched, for
the ordinary caller and the heavy one: the base (`results/7e3d8c75_*`, bound lists) and pull request 138 as fixed
(`results/6ba232be_*`, stored rows at their best). A spike may drive the benchmark's own workloads through a
prototype statement if that is cheap; it need not.

### Phase 1 ends with a design memo and a hand-back

Write the memo into the work directory, following the house rules for everything under `agents/` (objective and
impersonal: no person, no "I", "we" or "you", no mention of an agent or a developer; Markdown, one line per
paragraph; at most 16 children per subdirectory):

- `agents/2026-12-16-google-drive-scale-performance/specs/grants-read-through-the-closure.md` — the spec: the
  outcome wanted, the design, each decision with the alternatives measured and the count that decided it, what is
  deleted, what is kept, what is out of scope, the acceptance criteria (as counts and plan shapes a test can
  hold, on both engines), and the risks. It supersedes
  `server-side-visible-set-and-grant-materialization.md`; say so in both.
- `agents/2026-12-16-google-drive-scale-performance/spikes/` — the spike scripts and SQL that produced the counts,
  kept as run, with a short `README.md`.

Commit both on the branch (do not push). Then **stop and report** (your final message of Phase 1): the design in
ten sentences; the decision table (question, choice, the count that decided it, what was rejected); what you
would delete and keep, in lines; what the ordinary caller and the heavy caller pay per verb against both
baselines; where your design is worst and how bad; what you are unsure of; anything that would change a verb's
result or the public API (that goes to the owner before it is built); and your build plan for Phase 2 as a list of
commits. If the spikes show the approved direction is wrong (for example the ordinary caller cannot be held
level, or SQLite cannot serve it), say that plainly with the evidence instead of building around it.

## Phase 2 (only after the lead answers): build, tests first

- Tests first, at the layer the behaviour lives: each new behaviour's test written and seen failing before the
  code; count operations and pin plan shapes, never wall-clock. A differential test must judge the new reads
  against an independent judge (the resolved rights judging each entry in application code, or the bound-list
  statements, whichever you keep) across the rights changes and verbs `probe_a.py` covers, on both engines. Run
  each new plan pin alone at least six times, and once before the statistics load.
- Work forward on the branch: commits that remove the per-caller machinery and add the new reads. Do not rewrite
  history. Keep what the reviews found good and independent (the folded cold resolution of 6 statements where the
  base sends 9, the closure table and its writers, the `remove_member` fix) unless your design replaces it.
- `SCHEMA_FORMAT_VERSION` stays 42: this pull request owns that number and pull requests 139 and 140 hold 43 and
  44. The benchmark keys its snapshots by that number alone, so rebuild the two `s42` snapshots when the schema
  under them changes, and say that you did.
- Pull requests 139 (`/tmp/claude-0/s/369549116152/scratchpad/wt/pr139`, read-only) and 140 are stacked on this
  branch. Do not touch them. Report which names they use that your redesign removes or changes, so the cost of
  merging forward is known.
- Checks: the test files you touched and those covering the code you touched, on SQLite and Postgres, at most 3
  workers; `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`,
  `tests/lint`; `scripts/docs.sh check` only if `bun` is present and you touched a docstring of the public API. Do
  not run the whole suite or `scripts/ci.sh`: the pull request's CI is the gate, and it holds 100% coverage, so
  every line you add is exercised and no line you leave is unreachable.
- Proof: the benchmark on your head, both engines, `--fronts all`; `compare --strict-gate` against the base and
  against pull request 138 as fixed; every regression line read and explained; the superseded result files
  removed, `results.md` regenerated by the in-tree `report`; never an entry in `accepted.py`. Add a benchmark
  front only where the harness is blind to what the design is worst at, in a commit of its own.

## Where, and the rules of the machine

- Worktree and branch: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138`, branch
  `perf/arch-1-grant-materialization`, tip `31f974fd` (pushed; clean). Commit there. NEVER push, rebase, amend, or
  touch another worktree or `/home/user/vfs`. The base is commit `8ec2fb58`.
- Scratch: `/tmp/claude-0/s/369549116152/scratchpad/agents/redesign138/` only (outside the checkout; nothing but
  your commits is written into the checkout).
- Postgres 16.16 with pgvector 0.8.1 at `127.0.0.1:15416`, role `vfs` / password `vfs`, superuser. If it is down,
  `pg_ctlcluster 16 main start`. Create your own databases named `rd138_*` (with `CREATE EXTENSION vector` where
  needed) and drop them when done. Never touch `vfs_bench_tpl_*` except the `s42` rebuild named above.
- Benchmark environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`; the harness README is
  `agents/2026-12-16-google-drive-scale-performance/bench/README.md`; a run is about 8 minutes on Postgres and 5 on
  SQLite. Earlier run scripts: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix138b/`.
- This is a uv project: `uv run ...` from the worktree root. No Rust change is expected; if you make one, run
  `uv sync --all-extras --group dev --reinstall-package vfs-py`.
- Every shell command gets a timeout of about twice a stated estimate. A timeout that fires is a finding.
- Never run `git checkout -- <file>`, `git restore` or `git stash`; undo an experiment from a backup copy in your
  scratch. Imports at the top of the file; comments at most 2 lines; no spec or review numbers in code comments or
  docstrings; `assert` narrows and never validates; no numpy.
- Do not start subagents: the machine stays quiet for your counts.
- Commit messages name the change in words and end with the attribution lines your own session instructions give.
