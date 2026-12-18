# Brief: independent review of vfs pull request 140 (path-ordered chunk ordinals for search)

You are the one independent reviewer of this pull request. You did not write it. You have the machine to yourself.
The owner's three questions, in order of weight: **will it scale, is it secure, is it correct.** A fourth was added
later and carries equal weight: **is this the right design** — high performance matters, and so do simplicity and
maintainability. Do not "overfit to the benchmark": a count that got better is evidence, not a verdict.

## What is under review

Repository `claygendron/vfs` (Python package `src/vfs`, required Rust extension `crates/vfs-core`).
Pull request 140: range `origin/perf/arch-2-recursive-cte-traverse..origin/perf/arch-3-path-ordered-search`,
base `828dd075`, tip `6f672981`, schema 43 → 44, +2,878 / −378 lines in 30 files. It is the top of a stack of four
(137 ← 138 ← 139 ← 140); the three below it have their own review and are NOT yours to re-review. Report only on
what this range changed, but read whole files at the tip to judge a change.

- Checkout of the tip (detached, built, read-only for you): `/tmp/claude-0/s/369549116152/scratchpad/wt/pr140`
- Checkout of the base's source (`fc2cb009`, identical `src/` to `828dd075`): `/tmp/claude-0/s/369549116152/scratchpad/wt/pr139`
- Diff: `git -C /home/user/vfs diff origin/perf/arch-2-recursive-cte-traverse..origin/perf/arch-3-path-ordered-search -- <path>`
- The spec the change was built from is in the tip's tree under `agents/`, file `path-ordered-chunk-ordinals-for-search.md`.
- The PR description: `gh api repos/claygendron/vfs/pulls/140 --jq .body`. It and the commit messages are the
  author's **claims**: material to test, never facts to repeat. It cites an "independent audit" that left no file,
  and a benchmark table from an older gate that could not see bytes sent or work inside the server.

## Read first

- `/home/user/vfs/AGENTS.md`: "Production posture" and "The reference deployment" (10,000,000 files, about
  100,000,000 chunks, 150,000 verb calls a day, 1,050,000 file writes a day, 11,000,000 index visits a day, a daily
  full rebuild, a partial index pass every 15 minutes, 10,000-file batches, the "Per lock" rules). Name the
  multiplier a cost rides on, then multiply.
- `/home/user/vfs/.claude/skills/scale_review/SKILL.md`, `adversarial_review/SKILL.md`, `verify_findings/SKILL.md`,
  `contract_review/SKILL.md`: use them as method. Do NOT write a review file anywhere in a repository.

## Where to dig (the lead's first structural read; treat each as a hypothesis to test, not a conclusion)

1. **Stale numbering is the security surface.** Each full rebuild numbers every chunk in path order
   (`vfs_lex_docs.lex_ordinal`), so a directory subtree is one contiguous range (`vfs_lex_entry_ranges`). Search
   turns the caller's visible paths into ordinal intervals and prunes by them. A file that moves, is restored,
   purged, replaced by `copy(replace=True)`, accepted or resplit after the rebuild has a stale number; the table
   `vfs_lex_drift (epoch, entry_id)` is supposed to name every such entry, written by `record_lex_drift` from eight
   or more call sites in `acceptance.py`, `indexing.py`, `topology.py` and `trash.py`. **Find a write path that
   changes where an entry lives, or who may see it, and does not record drift.** Enumerate every verb and every
   internal path that changes a path, a parent, a tombstone, a body or a chunk set (move, rename of a directory
   with 10,000 descendants, restore from trash, purge, copy with replace, overwrite, edit, accept, relabel, a grant
   or revoke, a posture change, a partial index pass, a batch write of 10,000). For each: does a search by a caller
   who may NOT see the entry's new place return it, score with it, or count it in a statistic? Does a caller who
   MAY see it lose it? Executed repros on both engines. A leak of a row or of a score that reveals hidden content
   is `critical`.
2. **Races.** A move that commits between the search's interval computation and its scoring; a rebuild that
   publishes a new epoch mid-search; drift recorded for epoch N while epoch N+1 publishes (`indexing.py` seals
   epoch-0 drift near line 651 and deletes the built epoch's drift near line 724); two writers. Is drift written in
   the same transaction as the change it records? On SQLite and on Postgres?
   `_seal_prebuild_drift` reads every unsealed drift id under a row lock, copies them to the live epoch and deletes
   them: what does a move that commits during the rebuild's scan do, and does any writer wait behind that lock for
   longer than a commit (the "Per lock" rules)? It also loads every unsealed id into memory at once.
3. **Scale of the write side.** What does a directory rename over 100,000 descendants write into `vfs_lex_drift`,
   in how many statements, and does each statement stay inside the bind caps (SQLite 32,766 variables, asyncpg
   32,767)? What does search cost when drift holds 1%, 10%, 50% of the corpus (the day before a rebuild at
   1,050,000 writes a day)? Does a search read the whole drift table? What does the rebuild now add per index
   visit (ordinal assignment, prefix sums, the rewritten column) at 100,000,000 chunks, in memory and in
   statements? Is the ordinal column rewritten for every row on every rebuild, and what does that do to WAL and
   to the partial passes between rebuilds (do chunks indexed by a partial pass get a number at all)?
3b. **Does a search cost in proportion to the day's writes?** (The lead read this and did not run it.) In
   `lexical.py` at the tip, `_base_visible_stmt` has an arm that selects every row of `vfs_lex_drift` for epochs
   `{0, base}` with no bound, on every search by a caller who is not the system. `_resolve_base_visible` then hands
   the whole set to `_reconcile_drift`, which issues one membership statement per chunk of drifted ids against
   `vfs_lex_entry_ranges`, then a `vfs_lex_docs ⋈ entry` read of every chunk row of every drifted entry, and judges
   each row with `view.holds` in Python. `indexing.py` near line 385 records drift for `previously_indexed` entries
   in a partial pass, which reads as: every file overwritten since the last full rebuild is drift. If so, at the
   reference deployment the drift table holds about 50,000 entries by the end of a working day and about 1,000,000
   after the nightly batch, and one search fetches and judges that many entries' chunk rows (about ten each) before
   it scores anything. Measure it: one search by a caller with a single small grant, after 0, 100, 1,000 and 10,000
   overwritten files followed by a partial pass, on both engines; report statements, rows fetched, bytes received
   and blocks or VM steps at each step. Say whether the growth is linear in drift, and whether the system caller
   and a caller with no drift-affected grants pay it too. The same question for the owner arm (arm 4): it joins
   `entry` to `vfs_lex_entry_ranges` for every entry the caller owns outside their grant spans; what does a caller
   who owns 100,000 files pay per search?
4. **Exactness claim.** The change claims per-caller BM25 statistics (`n_docs`, `avg_dl`, document frequency over
   the visible set only) are exact, so a hidden file never shifts a visible score. Test it: two corpora that differ
   only in a file the caller cannot see must give bit-identical scores and order, before and after drift, on both
   engines. Then say what the exactness costs in code and work, since the simpler alternative (statistics over the
   whole corpus) is the design question the owner must decide — give the owner the numbers for that decision, and
   say plainly what an attacker learns from a score under each choice.
5. **Vector leg.** Exact cosine top-k for narrow scopes through `lex_ordinal = ANY(bigint[])`; `hnsw.ef_search = 2*depth`
   and `hnsw.max_scan_tuples = max(depth*200, 20_000)`. Are the settings transaction-local (a transaction pooler
   must not leak them to another client)? Does the array stay bounded? Where is the narrow/wide switch, and what
   happens one element either side of it? Does recall fall when the caller sees a thin slice of a large corpus?
6. **Rust kernel.** `crates/vfs-core/src/lexical.rs` interval-pruned scoring: bounds, overflow, an empty interval
   list, overlapping or unsorted intervals, an ordinal past the end, panics across the pyo3 boundary. Protocol
   version and index format version bumps: does an old index fail loudly?
7. **Tests.** Would a test catch a writer that forgets drift? Is there one test per writer, or one shared
   property test over every verb? Is anything pinned with a loosened bound? Do the new tests assert counts or clocks?
8. **Design.** Two tables, a column and about 1,070 lines in `lexical.py`. What is the smallest design that gets
   most of the gain? Could the ordinal be the only new state (no drift table) if stale entries were handled another
   way? Is the drift obligation one that a future write path will forget — and if so, can it be enforced in one
   place (a trigger, the session flush, one choke point every path change already passes) instead of at eight call sites?

## The benchmark numbers you start with

The stack's benchmark harness (it counts round trips, bytes each way, Postgres blocks, SQLite VM steps, WAL bytes
and temp blocks; clocks never gate) has been run on this pull request's tip and on its base, both engines, scale
`small` (about 6,000 kernel files, 173 workloads, all `ok` on both).

- Harness and how to use it: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137/agents/2026-12-16-google-drive-scale-performance/bench/README.md`
  (the top section re-measures one workload in seconds: `run --fronts <front> --workloads '<glob>'`, then
  `compare --only-common`). Run it from that work directory with `/tmp/claude-0/s/369549116152/scratchpad/wt/pr140/.venv/bin/python`,
  with `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`. Write its output only under your scratch
  directory. Do not edit the harness or the committed result files.
- Result files: `.../2026-12-16-google-drive-scale-performance/results/6f672981_{postgres,sqlite}_small.json` (tip) and
  `fc2cb009_*` (base). The generated page: `.../2026-12-16-google-drive-scale-performance/results.md`.
- Full comparisons of tip against base: `/tmp/claude-0/s/369549116152/scratchpad/bench/v4/cmp_postgres_fc2_6f6.txt` and
  `/tmp/claude-0/s/369549116152/scratchpad/bench/v4/cmp_sqlite_fc2_6f6.txt` (check the exact names with `ls`).

What they show, to confirm or refute, not to repeat: against its base the tip has 84 regressions and 48
improvements on Postgres, 43 and 37 on SQLite. Every ranked search issues one more statement (one more round trip
on Postgres). Bytes received by a ranked search now grow with the caller's grant count: at 10,000 grants, warm,
lexical 142,775 -> 773,268 bytes and vector 171,414 -> 787,816 on Postgres, with 3 extra slow-start round trips;
bytes sent fall 80 to 90% on some searches. Postgres lexical blocks fell sharply at few grants (1 grant 1,294 ->
359; 10 grants 6,794 -> 396) and barely at many (1,000 grants 8,498 -> 7,540). On SQLite the 10,000-grant rung got
dearer (lexical 457,500 -> 677,300 VM steps). `index_rebuild_full` on Postgres went 124 -> 141 statements. The
answer of `search_hybrid_unscoped_system` changed (fingerprint differs): find out whether the new answer or the old
one is right. Modelled cross-region totals for a ranked search at 1,000 grants rose about 10% (lexical 724.7 ->
805.2 ms). Scale `small` cannot show a cost that grows with the corpus or with drift (the benchmark never writes
before it searches): build your own larger shape where a finding needs one, and say what size you used.

## Running things

- `cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr140 && uv run --no-sync python <script>` or
  `uv run --no-sync pytest <one file or -k expr> -n 0 -p no:cacheprovider`. Never run `uv sync`, `cargo build` or
  the whole suite. At most 2 worker processes.
- Every shell command gets a timeout of about twice your estimate. A timeout that fires is a finding to diagnose.
- Scratch files ONLY under `/tmp/claude-0/s/369549116152/scratchpad/agents/rev140/`. Never edit, stash, checkout,
  commit, push or fetch in `/home/user/vfs` or any checkout under `wt/`. To mutate a source file, copy the package
  to your scratch directory and mutate the copy. Post nothing to GitHub.
- Postgres 16 with pgvector 0.8.1 is at `postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs` (role `vfs` is a
  superuser; `pg_stat_statements` is loaded). Create your own databases named `rv140_<something>`, with
  `CREATE EXTENSION vector`, and drop them when done. Do not touch databases named `vfs_bench_tpl_*`.
  It is Postgres 16: a claim about another major version stays UNVERIFIED.
- Stop only processes you started. Leave nothing running.

## Evidence standard

- **VERIFIED** needs an executed reproduction (script path and the output that shows it) or, for a pure reading
  finding, the exact lines with `path:line` at `6f672981` and a traced call path from a public verb.
- Try to refute each finding before it goes in the report: reproduce it, check whether a docstring or the spec
  declares it on purpose, check a real caller reaches it. Drop what is refuted. Label the rest UNVERIFIED.
- Do not pad and do not report style.

## What to return (your final message)

1. One line: what you ran, on which engines.
2. A verdict line beginning "Lands" or "Does not land yet".
3. Findings, most severe first. For each: `path:line`; a title of at most 12 words; severity (`critical` leak,
   corruption, wrong results; `major` broken contract or breaks at the reference deployment; `minor`; `question`);
   category (`scale`, `security`, `correctness`, `concurrency`, `tests`, `design`); what is wrong in short plain
   sentences; the failure at the reference deployment with numbers; evidence; the direction of a fix in one or two
   sentences.
4. The design answer: is this the right design, what is the smallest alternative, and the numbers the owner needs
   to choose between exact per-caller statistics and whole-corpus statistics.
5. A ledger: what you checked and found clean, and what you did not reach and why.

Under about 2,000 words. Short sentences, one idea each.
