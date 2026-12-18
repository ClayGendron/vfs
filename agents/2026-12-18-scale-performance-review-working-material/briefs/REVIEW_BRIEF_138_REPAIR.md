# Brief: independent review of pull request 138 of `claygendron/vfs` as repaired

You are the one independent reviewer of this work. You did not write it. You have the machine to yourself (4 cores,
15 GiB). The owner's questions, in order of weight: **will it scale, is it secure, is it correct**, and with equal
weight **is this the right design**: high performance matters, and so do simplicity and maintainability. The owner
has warned against "overfitting to the benchmark": a count that got better is evidence, not a verdict.

## What is under review

Repository `claygendron/vfs` (Python package `src/vfs`, required Rust extension `crates/vfs-core`). Pull request 138
(`perf/arch-1-grant-materialization`, schema 41 -> 42) stores a heavy caller's grant spans and roads in database
tables (`vfs_rights_spans`, `vfs_rights_roads`, `vfs_rights_span_state`, with `vfs_principal_closure`), written by a
background task once a caller passes a threshold, so a read joins the stored rows where it would bind the caller's
grant list. It sits on pull request 137, which was repaired and pushed (`8ec2fb58`, code head `7e3d8c75` plus a
three-line index hint). A builder merged that base into this branch and repaired this pull request's review
findings. Two ranges matter:

- **The pull request as it would now land on its base**: `8ec2fb58..5d77a860` restricted to `src crates tests`
  (about +2,760 / -255 lines; `git diff --stat 8ec2fb58..5d77a860 -- src crates tests`). Judge this first: it is
  what `dev` would gain after pull request 137.
- **The builder's work**: the merge `221b120d` (and `c34e9654`), then `32ae9bc7`, `cd4cabb8`, `2a8b6b2a`,
  `5aa08938`, `d92f52a7`, `03999ddc`, `082a9bef`, `2cf8b45c`, `6c9cdf2d`, `5d77a860`. Each commit message is the
  author's **claim**, to test. The pull request before any repair is `39e0e731`.

Paths:
- Checkout of the repaired head (built): `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138` (branch tip `c4030d3f`,
  which adds only benchmark result files over `5d77a860`).
- Checkout of the base (built): `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137` (`8ec2fb58`).
- In the pr138 checkout, `agents/2026-12-16-google-drive-scale-performance/`:
  `reviews/2026-12-16-code-review.md` section "Second change" (the first review's six majors and minors, with
  reproduction scripts under `reviews/repro/matsec138`, `matscale138`, `lead`);
  `reviews/2026-12-17-code-review-repair-of-the-first-change.md` (what the base's repair decided);
  `results/5d77a860_{postgres,sqlite}_small.json` (this head), `results/7e3d8c75_*` (the base);
  `bench/README.md` (the harness; re-measure one workload in seconds).
- Comparisons already produced: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix138/cmpZ_{postgres,sqlite}_vs_{base,39e0,partA}.txt`.

## Read first

- `AGENTS.md` at the checkout root: "Production posture", "The reference deployment" (10,000,000 files, 1,000
  people and their agents, 150,000 verb calls a day, rights changes a person's act a few times a day, the "Per
  lock" rules: a read never waits on a writer or a rights change; a lock other callers need is held for the length
  of a commit), "Performance tests", "Code smells".
- `.claude/skills/code_review/SKILL.md` and the lens skills it names: use them as method. Do NOT write a review
  file anywhere in a repository; your final message is the review.

## What to establish

**A. Security and correctness of stored rights (weigh this most).** A stored row is a cached decision about who
may see what. Find a sequence after which a read by a caller with stored spans returns a row, a score, a count or
an error that depends on something the caller may no longer see, or misses a row the caller may see. Executed, on
both engines. Sequences to try, at least:
1. Every kind of rights change followed at once by a read: grant, revoke, a group grant, add and remove a member
   (nested groups), a posture change, a relabel, an owner change, a move of a granted directory, a trash and a
   restore of a granted path, a purge. Is the next read answered from the stored rows of the old stamp, the new
   stamp, or inline? Is there any window where the old stamp's rows are joined after the change committed?
2. The writer now commits each slice in its own transaction at READ COMMITTED, with the state row last
   (`d92f52a7`, `6c9cdf2d`). Interrupt it between slices (kill the task, raise in the seam, close the engine), then
   change the caller's rights, then let a later run finish. **Can rows written for an earlier attempt be read as
   part of a later stamp?** The builder reports that "orphan rows from a materialization interrupted at a stamp
   that later goes stale are never swept". Find out what a stamp is (a revision counter? can two different rights
   states of one caller ever carry the same `(principal_id, stamp, keeps_folders)` key: a rollback, a restore from
   backup, two databases, a wrapped counter, a stamp computed from a per-caller revision that another change does
   not bump?). If stale rows can be unioned into a current stamp, that is `critical`.
3. Two writers storing the same caller at once now skip rows another writer committed. Can the two hold
   different resolutions (one computed before a revoke, one after) and leave a mixed set under one state row?
4. The sweep deletes one slice of one stale stamp per transaction. Can it delete rows of a stamp a reader is
   using (a reader that checked the state row, then joins spans in a later statement, at READ COMMITTED on
   Postgres and in SQLite's WAL mode)? A read that silently loses rows is `critical` as a wrong result.
5. Parity: for callers on both sides of the threshold and for the same caller before and after its rows are
   stored, every verb (`stat`, `read`, `ls` paged, `glob`, `grep`, lexical, vector and hybrid `search`, `traverse`)
   returns identical rows, scores and errors. Use the two-corpus method too: two corpora that differ only in a
   file the caller cannot see give identical answers.
6. The queue holds at most 256 names. What happens to the 257th caller: is it stored later, never, or silently
   dropped? Does a caller that is never stored still get correct (inline) answers?
7. `rights:after-open` is a new seam in production code (`cd4cabb8`). Is it inert in production? Does the
   torn-compile check it guards work (apply the `closed = opened` mutant to a copy)?

**B. Scale.**
8. **A group grant's cost.** The benchmark's `group_grant_then_20_members` writes 5,574,155 WAL bytes and reads
   115,889 blocks here against 679 and 1,457 on the base, with 225 background statements. Measure the write as the
   group grows: groups of 20, 100 and 500 members who each hold 1,000 grants, one grant to the group: rows
   written, WAL bytes, statements, transactions, the longest any single transaction holds a lock another caller
   needs, and how long members read through the inline path before their stored rows are current again. Say what
   that is at 1,000 people. Does a grant to a group every member of which is below the threshold write anything?
9. **Does a stored caller's read cost in proportion to what it returns?** Postgres blocks, warm, base against
   this head: traverse at 1,000 / 10,000 grants 25 / 25 -> 82 / 504; grep 151 / 151 -> 369 / 845; lexical search
   9,100 / 37,578 -> 14,711 / 73,493; `ls` 26 / 26 -> 47 / 326. Bytes sent fall (traverse 660,695 -> 974; grep
   661,811 -> 2,090) and engine work now grows with the caller's grants. Find, per verb, the statement and the
   plan step that visits rows in proportion to the caller's stored spans, and whether an index order or a join
   order fixes it in a few lines. Say plainly whether the stored path is a net gain at 1,000 and at 10,000 grants
   once bytes, round trips and engine work are all counted (the harness's network model gives a figure for a
   remote database).
10. **Search still sends the grant list.** A lexical search at 10,000 grants still sends 1,683,918 bytes (base
    3,023,692), and a Postgres vector search still sends one statement per visibility clause: 19 / 19 / 20 / 29 /
    122 statements at 1 / 10 / 100 / 1,000 / 10,000 grants, as on the base. Which statements of a stored caller's
    search still bind the grant list, and why? The base's review found that joining the *bound* visible set makes
    Postgres sort every chunk (the planner misestimates an `unnest`). The stored spans are a real table with
    statistics: test with `EXPLAIN (ANALYZE, BUFFERS)` at 1,000 and 10,000 grants whether a vector statement that
    joins `vfs_rights_spans` (plain join, then with the join order pinned) keeps a bounded sort, no sequential
    scan of chunks and 0 temp blocks, and returns the same rows as the fan. Report buffers, temp blocks, rows.
11. **SQLite.** The background writer against callers (`reviews/repro/matscale138/p2_sqlite_contend.py`): writes
    completed and the longest stall, with the writer on and off. Is storing rights worth having on SQLite at all,
    where no bytes cross a network? What would be lost if SQLite never stored?
12. **A fresh connection and a first call**: `fresh_stat` shows 14 background statements. What does a caller's
    first call cost, and does a read ever wait on the writer (the "Per lock" rules)?
13. The remaining regression lines against the base in the comparison files: which are real, which are artefacts.

**C. The builder's fixes.** For each of the first review's findings (sweep deletes current rows; production code
detects a test's replacement; background writer starves SQLite callers; sweep is one transaction and the only
cleanup; queue holds whole resolutions and drops errors; SQLite owner skip scan) and each minor: fixed, partly, not
or worse, by your own executed check, with one count. Apply one mutant per fix to a copy and run the pinning test.
Does any new test assert elapsed time? Are pins that were tightened to equalities deterministic (run each 5 times
alone)? `tests/support/statements.py` drops the background writer's statements from every count: can that hide
work a verb itself does?

**D. The merge.** Every decision of the base's repair must hold on this branch: planner settings scoped to the
transaction; no `visible_span_entries`; glob sends no rights predicate; search candidates in slices of the budget;
`write_vectors` one executemany; the vector leg's two shapes; clauses built only where read; the visible-corpus
aggregate driven from the visible set and held to the docs' entry index on SQLite. Confirm each by reading the
merged code, and name anything the merge brought back.

**E. Design judgement (give the owner the numbers for a decision).** The present design is a cache in the
database: rows per caller, written lazily by a background task after a threshold, stamped, queued and swept; about
1,470 source lines, three tables, a background writer. The alternative the lead is weighing: **rows per principal
(a user or a group), written in the same transaction as the grant, revoke or membership change, joined to the
caller through `vfs_principal_closure` at read time**: no stamp, no queue, no background writer, no sweep; a group
grant writes one principal's rows. Answer independently, from the code and from measurement where you can:
- What does a caller's resolved rights hold that rows per principal joined through the closure could not express
  (merged spans across principals, holes, the owner's road, per-rung levels, acting for several principals,
  relabel marks, `keeps_folders`)? For each: can a statement express it, and at what cost?
- Prototype the read side in SQL only (no source change): for one stored caller in two groups, write the
  statement that answers one `grep` candidate filter or one `ls` page from per-principal rows through the closure
  (you may build the per-principal rows in a scratch table from the existing per-caller rows or from the grants
  table), and compare its plan and buffers with the present stored-span statement at 1,000 and 10,000 grants.
- What would be deleted (files, tables, tests, lines), and what would get worse?
- Your recommendation: land this design as repaired; land it with named changes; or do not land it and respecify.

## Running things

- `cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138 && uv run --no-sync python <script>` or
  `uv run --no-sync pytest <one file or -k expr> -n 0 -p no:cacheprovider` (at most 2 workers). Never run
  `uv sync`, `cargo build`, the whole suite or `scripts/ci.sh`. The same for the base in its checkout.
- Every shell command gets a timeout of about twice your estimate. A timeout that fires is a finding to diagnose.
- Scratch files ONLY under `/tmp/claude-0/s/369549116152/scratchpad/agents/rev138b/`. Never edit, stash, checkout,
  restore, commit, push or fetch in `/home/user/vfs` or in any checkout under `wt/`; when you `tee` output, write
  it to your scratch directory, never into a checkout. To mutate a source file, copy the package
  (`cp -r .../wt/pr138/src/vfs <scratch>/mut/vfs`, with the built `_native` extension beside it) and put the copy
  first on `PYTHONPATH`. Post nothing to GitHub.
- Postgres 16.16 with pgvector 0.8.1: `postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs` (role `vfs`, password
  `vfs`, superuser; `pg_stat_statements` loaded). If it is down: `pg_ctlcluster 16 main start`. Create your own
  databases named `rv138b_<something>` with `CREATE EXTENSION vector`, and drop them when done. Do not touch
  `vfs_bench_tpl_*`. The engine test legs read `VFS_TEST_POSTGRES_URL`. A claim about another Postgres major
  version stays UNVERIFIED.
- Benchmark environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`. Write harness output only under your scratch
  directory. Do not edit the harness or the committed result files.
- Stop only processes you started. Leave nothing running.

## Evidence standard

- **VERIFIED** needs an executed reproduction (script path and the output that shows it) or, for a pure reading
  finding, the exact lines with `path:line` at `5d77a860` and a traced call path from a public verb.
- Try to refute each finding before it goes in the report: reproduce it, check whether a docstring declares it on
  purpose, check a real caller reaches it, and check whether the base already does the same (then it is
  `pre-existing`, reported once, briefly). Drop what is refuted. Label the rest UNVERIFIED.
- Do not pad and do not report style.

## What to return (your final message)

1. One line: what you ran, on which engines.
2. A verdict line beginning "Lands" or "Does not land yet", for the pull request as repaired.
3. A table: each of the first review's findings and minors with its status now and the one count that shows it.
4. New findings, most severe first. For each: `path:line`; a title of at most 12 words; severity (`critical`
   leak, corruption, wrong results; `major` broken contract or breaks at the reference deployment; `minor`;
   `question`); category; whether the builder's work introduced it or the pull request already had it; what is
   wrong in short plain sentences; the failure at the reference deployment with numbers; evidence; the direction
   of the smallest fix, and whether that fix is a subtraction, a few lines, or a new mechanism.
5. The design answer of section E, with the prototype's numbers and your recommendation.
6. What should be fixed on this branch now (small, behaviour-keeping), and what should be left.
7. A ledger: what you checked and found clean, and what you did not reach and why.

Under about 2,500 words. Short sentences, one idea each.
