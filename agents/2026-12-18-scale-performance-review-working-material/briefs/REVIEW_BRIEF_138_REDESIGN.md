# Brief: independent review of pull request 138 of `claygendron/vfs` as redesigned

You are the one independent reviewer of this work. You did not write it. You have the machine to yourself (4 cores,
15 GiB). The owner's questions, in order of weight: **will it scale, is it secure, is it correct**, and with equal
weight **is this the right design**: high performance matters, and so do simplicity and maintainability. The owner
has warned against "overfitting to the benchmark": a count that got better is evidence, not a verdict.

## What is under review

Repository `claygendron/vfs` (Python package `src/vfs`, required Rust extension `crates/vfs-core`). vfs judges every
verb call against row-level grants. A statement must learn the caller's rights. The base (pull request 137,
`8ec2fb58`) binds the caller's resolved grant list into each statement: 660 KB a `grep` for a caller of 10,000
grants. Pull request 138 first stored a per-caller copy of the grants in three tables written by a background task;
that design was reviewed twice, found to cost more than it saved, and **deleted**. The redesign under review:

- **Postgres:** a caller of more than 8 pieces is not sent its grants. Each rights-carrying statement names the
  caller's principals in SQL (the caller, and its ancestors in `vfs_principal_closure`), reads their `vfs_grants`
  rows through `uq_vfs_grants_key (principal_id, path_prefix) INCLUDE (level)` once per statement, builds one
  multirange over the new type `vfs_path_range`, and either filters candidates with it or drives one keyed read
  of `vfs_entries` per range. The resolver stays in Python and tells the statement only how the final rights
  differ from the plain rows: `widened`, `sealed`, `joined` (law: `((rows OR widened) AND NOT sealed) OR joined`).
- **SQLite:** takes the base's bound statements for every caller (no bytes cross a network there).
- **Listing (`ls` of a directory with hidden children):** one statement on Postgres, built last and alone.
- Callers of 8 pieces or fewer, several subjects, anonymous, and large differences keep the base's bound path.

Ranges and paths:
- **The pull request as it would land on its base**: `8ec2fb58..3fc4493e` restricted to `src tests`
  (`git diff --stat 8ec2fb58..3fc4493e -- src tests`). Judge this. `SCHEMA_FORMAT_VERSION` stays 42.
- Checkout of the head (built): `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138`.
- Checkout of the base (built): `/tmp/claude-0/s/369549116152/scratchpad/wt/pr137` (`8ec2fb58`).
- In the pr138 checkout, `agents/2026-12-16-google-drive-scale-performance/`:
  `specs/grants-read-through-the-closure.md` (the spec, with "Choices closed on review" and "What was built");
  `spikes/` (the experiments behind it); `research/2026-12-17-no-project-studied-keeps-a-per-caller-copy-...md`
  (prior art); `results/` (benchmark results of the head and of the base `7e3d8c75`); `bench/README.md` (the
  harness; one workload re-measures in seconds).
- Source head is `fb642216`; `3fc4493e` adds the spec's "What was built" and the result files. Commits on the
  base, in order: `530b0816`, `46c5d8a2`, `568bdc2f`, `2360f7da`, `e80e9385` (the closure read), `62ffabd2`
  (SQLite back on the bound path), `94fbed2e` (the listing statement, whole listing, `roads.py`; also the fix of
  a Postgres 17+ Seq Scan and server-free coverage tests), `a5700afe` (the same statement for a page and under
  a row ceiling: **the builder's own extension beyond its instruction**, kept separate so it can be dropped),
  `fb642216` (the statement returns only the columns asked). Each commit message is a **claim**.
- The builder's comparison files: `/tmp/claude-0/s/369549116152/scratchpad/agents/redesign138/bench_fb642216/cmp_{base,prev,stored}_{postgres,sqlite}.txt`
  and its check log `/tmp/claude-0/s/369549116152/scratchpad/agents/redesign138/part2/final_checks.log`.
  Every statement in them is a **claim**.
- The builder's claims in short, to test: 68 plan and differential tests pass on each of Postgres 16, 17, 18,
  19; coverage of the changed files is 100% with no server; strict gate against `7e3d8c75` exits 1 on both
  engines; on Postgres the failures are nine blocks-for-bytes rows (traverse and the ladder shapes), four
  `fresh_*` rows (+1,163 bytes sent on a new connection, 3 statements fewer), and two `glob` rows it attributes
  to the snapshot; on SQLite no row regresses and three ladder shape ratios rise although every count fell;
  Postgres `ls /users` is 7 statements and 375 to 1,858 blocks against the base's 9 to 10 and 31,213 to 37,272;
  SQLite listing and every `glob` keep the base's road check; the listing returns every child and Python drops
  the hidden ones (about 410,000 bytes received, as on the base).

## Read first

- `AGENTS.md` at the checkout root: "Production posture", "The reference deployment" (10,000,000 files, 1,000
  people and their agents, 150,000 verb calls a day, three in four of them reads, rights changes a few times a
  day; "a read must cost in proportion to what it returns"; the "Per lock" rules), "Performance tests", "Code
  smells".
- `.claude/skills/code_review/SKILL.md` and the lens skills it names: use them as method. Do NOT write a review
  file anywhere in a repository; your final message is the review.

## What to establish

**A. Security and correctness (weigh this most).** The statement now decides visibility from rows it reads itself,
plus three corrections the resolver hands it. Find a caller, a tree and a rights state for which any verb returns a
row, a count, a score or an error that depends on something the caller may not see, or misses a row it may see.
Executed, on Postgres; and on SQLite show the bound path is taken and agrees.
1. **An independent judge.** Do not reuse the builder's differential test as the oracle. Write your own judge that
   decides one path for one caller from first principles (the public `stat`/`read` verbs called path by path, or
   your own Python reading of grants, closure, posture, labels, owner and seals), and compare every set-returning
   verb against it: `ls` (plain and paged), `glob`, `grep`, lexical, vector and hybrid `search`, `traverse`,
   `tree`, trash listing. Randomize: nested groups (depth 3, a diamond, a group in two parents), grants on a
   directory and on its descendants, a grant on a name and on name + "0" and name + "-x" (ranges that touch
   merge), a grant on a file, on the root, on a path that does not exist, on a trashed path; every grant level;
   seals and holes inside granted subtrees; a folder joined outside every seal; postures at several depths;
   every `everyone_level`; owners null, the caller, and another; names around "/" in sort order (" ", "!", "-",
   ".", "0", unicode); callers of 8, 9, 250 and 2,000 pieces, so both sides of `INLINE_OPENS` are compared with
   each other as well as with the judge.
2. **The filter law and leg disjointness** in `visible_entries_through` (`ranges.py`): can one entry be returned
   by two legs (a count or an aggregate then double-counts), or by none? `_in_restated_grants`; the widened
   branches with `NOT in grants`; `everyone_level + 0 < need`; the owner leg. Named case: the `joined` branches
   exclude nothing an earlier leg returns, and the everyone leg is not kept out of the sealed region: can a row
   in a session's folder be returned by both? `_reading` refuses when `joined` is not inside `sealed`: why, and
   is that the only case it must refuse?
3. **`Visibility._reading` (`rights.py`)**: every condition that chooses the closure path. Find a caller for whom
   the closure path is chosen although the resolver's rights are not `rows + widened - sealed + joined` of what
   the statement will read: an acting-for caller, several subjects, a principal whose closure changed after the
   rights resolved, a grant or membership committed between resolution and the statement (the statement reads
   live rows; the Python re-judge reads the resolved rights): which wins, on which verb, and is any row leaked or
   any count wrong? The builder names one statement that is not re-judged in Python: the lexical visible-corpus
   aggregate. Attack it.
4. **Levels.** Each verb needs a level (read, add, contribute, read_write, and what a write needs). Does every
   statement read grants at exactly the levels the resolver would accept for that verb? Does any write verb take
   the closure path (the builder says none)?
5. **The listing statement** (`roads.py`, glue in `listings.py`, `rights.py` `listing_read` and `road_among`,
   `ranges.py` `held_between`, `grants.py` `Rights.judged_by_rows`). It decides, inside the statement that reads
   a directory's children, which hidden directories are "on the road" to something the caller may see. A wrong
   road either leaks that a hidden directory holds something, or hides a road the caller needs. Compare every
   `ls` (whole, paged at 1, 2, 7 and 100 a page, and under a row ceiling) against your own judge and against the
   base checkout's `ls` on the same world. The builder names these as the places to attack, in its order:
   (i) `Rights.judged_by_rows` is the only thing that decides when a SQL verdict is trusted: a region missing
   from what it excludes is a wrong road, silently; (ii) the statement assumes a live row's ancestors are live:
   can a live row exist under a trashed directory (trash a directory, restore a child, move into a trashed
   tree, purge)? (iii) liveness by `name_generation = 0` rests on a check constraint, and a lint under
   `tests/lint` was changed to read it as the live side: is the lint weaker now? (iv) page bounds
   (`first = lo || after`, `last = max(child || '0')`): names around "/", name + "0", name + "!", unicode,
   one row a page; (v) the walk's cap and its stops (`own_stop`, `open_stop`): an off-by-one leaves a child
   unjudged or misjudged; (vi) a NULL verdict falls back to the base's road check: does every NULL fall back,
   and what does a directory with many such children cost? (vii) three-valued `OR` in the verdict; (viii)
   `kids` is MATERIALIZED and returns every child; (ix) `listing_read` has no grant-count threshold, so every
   partial named caller's `ls` takes the statement: what does a caller of 1 and of 8 grants now pay against the
   base, on an ordinary directory and on the mount root (the builder measured the root 60 to 95 blocks dearer)?
   Directories with every child hidden, one visible grandchild far down, a visible entry that is trashed, a
   grant on a non-live path, a hidden directory whose only visible descendant is reached by `joined`: is the
   answer exact, or handed to the fallback, never silently short?
6. **Injection and identity.** Is anything about the caller or the scope interpolated into SQL text rather than
   bound (the schema name in `vfs_path_range`, the bounds string, collations)? Two mounts with two schemas on one
   engine: can a compiled statement of one be served to the other?
7. Mutants: for each of the points above that a test claims to pin, apply one mutant to a copy of the package
   and run the pinning test. Name any mutant that survives.

**B. Scale.**
8. **Cost in proportion to what is returned.** The builder measured 2 blocks per principal plus 17.5 blocks per
   1,000 grants per reading statement. Confirm by `EXPLAIN (ANALYZE, BUFFERS)` at 100, 1,000, 10,000 and 50,000
   grants and at 1, 10 and 100 principals (a caller in 100 groups). Where does it bend? What does a verb that
   issues several rights-carrying statements pay in total, and a statement that embeds the predicate more than
   once (each embedding is its own read of the grants)? Is the multirange built once per statement or once per
   candidate in any plan? Memory: the multirange for 50,000 grants.
9. **Plans whatever the statistics say, on every supported server.** Postgres 16 is at `127.0.0.1:15416`;
   CI's own images of 17, 18 and 19 are at ports `15417`, `15418`, `15419` (same role and database). CI went red
   on 17 to 19 at an earlier head because one arm of the grants read was planned as a Seq Scan of `vfs_grants`.
   Read what the builder did about it, then test it yourself: grants tables of 1,000, 100,000 and 1,000,000 rows;
   no statistics, fresh, and stale (gathered before the table grew 100 times); custom and generic plans; each of
   the four versions. Any plan that scans `vfs_grants` or `vfs_entries` whole, reads the grants per candidate, or
   spills to temp is `major`. Is the pin that guards this a count that holds on 15 to 19, or a plan shape that
   will break on the next server release?
10. **The accepted trade.** The owner has accepted more blocks read for far fewer bytes sent on Postgres. Verify
    the trade is what it is said to be: for each gated regression against the base, re-measure the row and say
    whether it is (a) the trade, (b) inherited from the folded cold resolution, or (c) not caused by this change.
    The builder attributes the two `glob` rows to a rebuilt snapshot (a smaller `vfs_entries` flips the planner
    to a Seq Scan on an identical statement) and the vector write row to HNSW randomness: reproduce or refute
    each (build the base on the same snapshot; run the write row three times on each side).
11. **Concurrency.** The closure path reads `vfs_grants` and `vfs_principal_closure` inside read statements.
    Does a read now wait on a grant, a revoke or a membership change in flight (it must not: the "Per lock"
    rules)? Is any read statement now inside a transaction longer than before?
12. **SQLite.** Confirm no SQLite statement outside the resolver reads `vfs_grants` or `vfs_principal_closure`,
    and that SQLite's counts equal the base's on the benchmark rows, with the reason for any that differ.

**C. Design judgement.**
- Is the Postgres/SQLite split held in one place (one decision, by an existing profile fact), or does it leak
  into callers? Count the `if profile...` branches the change adds.
- Is anything left of the deleted design (names, parameters, tests, docstrings, schema)?
- What in the new code is there only for a benchmark row? What would a maintainer struggle to change safely?
  Name the three hardest functions to hold in the head and say whether each earns its place.
- The listing statement: is it worth its complexity (351 lines, `roads.py`) against the base's road check, by
  its measured rows? Judge `94fbed2e` and `a5700afe` separately. The builder extended the statement to pages
  because over MCP every `ls` is a page (`limit` defaults to 32,768 in `src/vfs/mcp/verb_tool.py`), so the
  unpaged statement alone would serve only a direct Python call and three benchmark rows. Is that reading of
  the product right, and is the page extension sound enough to keep, or should it be dropped?
- The Postgres 17+ fix changed the statement (each ancestor of the scope is a row that drives one unique-key
  read) and the test (counts key loops; measures the second run). Is that the simplest sound fix?
- The builder admits several tests in the listing work were written after their code and mutation-checked
  afterwards. Run the test lens on `tests/storage/database/test_roads.py` hardest.
- Docstrings and the spec: does each claim match the code (run the contract lens)?
- Your recommendation: land as built; land with named changes; or do not land.

## Running things

- `cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138 && uv run --no-sync python <script>` or
  `uv run --no-sync pytest <one file or -k expr> -n 0 -p no:cacheprovider` (at most 2 workers). Never run
  `uv sync`, `cargo build`, the whole suite or `scripts/ci.sh`. The same for the base in its checkout.
- Every shell command gets a timeout of about twice your estimate. A timeout that fires is a finding to diagnose.
- Scratch files ONLY under `/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c/`. Never edit, stash, checkout,
  restore, commit, push or fetch in `/home/user/vfs` or in any checkout under `wt/`; when you `tee` output, write
  it to your scratch directory, never into a checkout. To mutate a source file, copy the package
  (`cp -r .../wt/pr138/src/vfs <scratch>/mut/vfs`, the built `_native.abi3.so` comes with it) and put the copy's
  parent first on `PYTHONPATH`. Post nothing to GitHub.
- Servers: Postgres 16.16 with pgvector 0.8.1 at `postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs` (superuser
  `vfs`, password `vfs`; if down: `pg_ctlcluster 16 main start`; always `PGPASSWORD=vfs` for `psql`/`createdb`).
  Postgres 17, 18, 19 in Docker containers at ports 15417, 15418, 15419, same role, database `vfs` (tmpfs; if a
  container is down: `docker compose -f /home/user/vfs/docker/compose.test.yml up -d --wait postgres17 postgres18
  postgres`; do not remove them). Create your own databases or schemas named `rv138c_<something>` and drop them
  when done. Do not touch `vfs_bench_tpl_*`. The engine test legs read `VFS_TEST_POSTGRES_URL`. A claim about
  Postgres 15 stays UNVERIFIED.
- Benchmark environment: `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
  `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
  `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`. Write harness output only under your scratch
  directory. Do not edit the harness, `accepted.py`, or the committed result files.
- Stop only processes you started. Leave nothing running.

## Evidence standard

- **VERIFIED** needs an executed reproduction (script path and the output that shows it) or, for a pure reading
  finding, the exact lines with `path:line` at the head and a traced call path from a public verb.
- Try to refute each finding before it goes in the report: reproduce it, check whether a docstring declares it on
  purpose, check a real caller reaches it, and check whether the base already does the same (then it is
  `pre-existing`, reported once, briefly). Drop what is refuted. Label the rest UNVERIFIED.
- Do not pad and do not report style.

## What to return (your final message)

1. One line: what you ran, on which engines and versions.
2. A verdict line beginning "Lands" or "Does not land yet".
3. Findings, most severe first. For each: `path:line`; a title of at most 12 words; severity (`critical` leak,
   corruption, wrong results; `major` broken contract or breaks at the reference deployment; `minor`;
   `question`); category; what is wrong in short plain sentences; the failure at the reference deployment with
   numbers; evidence; the direction of the smallest fix, and whether that fix is a subtraction, a few lines, or a
   new mechanism.
4. The gated regressions, each classed (a), (b) or (c) with your own measurement, base value, head value, ratio.
5. The plan results on 16, 17, 18 and 19.
6. The design answers of section C and your recommendation.
7. What should be fixed on this branch now (small, behaviour-keeping), and what should be left.
8. A ledger: what you checked and found clean, and what you did not reach and why.

Under about 2,500 words. Short sentences, one idea each.
