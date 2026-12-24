# The open pull requests reach dev in one order

A plan, written on 2026-12-23 against `dev` at `29591618`. It covers the eleven pull requests open on that day, #136 to #147. Each was reviewed, the fixes that keep behaviour were applied to its branch and pushed, and the fixes that would change behaviour were written as specs or are listed below as rulings. Nothing here is merged. A person presses merge.

The short version: merge in the order #136, #141, #137, #138, #139, #142, #143, #144, #147, #140. Close #146 without merging, since #142 holds it. Five faults and one wrong test count appear only when the two stacks meet, and git flags none of them. They are in [faults.md](faults.md), each with its patch.

## What changed after the first three merges

Later on 2026-12-23, #136, #141 and #137 were squashed into `dev`, which then stood at `87160619`. #138 and #139 were merged too, but each into the branch below it and not into `dev`, so `dev` did not hold them. The sections below this one describe the state before that and are kept as written; where they differ, this section holds.

- **#148 carries #138 and #139 to `dev`.** Its branch is `perf/arch-2-recursive-cte-traverse` at `561f69f5`: #139's head, a plain merge of `dev` as it stood before #137's squash, and a `-s ours` join of that squash, which was checked to equal the merge of #137's head with that `dev`. Its difference from `dev` is the 173 files between #137's head and #139's.
- **#142 holds #148's branch**, at `cddd2353`. The merge gave the 19 conflicts listed in [conflicts.md](conflicts.md) and took the files under [resolved/142/](resolved/142/), with the four fault patches of that merge.
- **#143, #144 and #147 hold the branch below each**, at `2fe806a9`, `8d9e5f40` and `7bc9c418`. #143's merge gave the three conflicts listed and took [resolved/143/](resolved/143/).
- **#140 holds #148's branch**, at `21a798c6`, with no conflict. Its merge with the tool stack, the renumbering and its two patches are still to do, after #147 lands.
- **Every open pull request now has `dev` as its base**, so none can be merged into a branch that is no longer current. Until the ones below it are squashed, each shows their changes as well as its own.
- **The top of the stack, with #140 added by [resolved/140/](resolved/140/), equals the trial tree** file for file.
- **The review of #142's merge added one commit, `f0db449a`**, merged up to #143 (`bcb2cd6c`), #144 (`d9228db7`) and #147 (`54a44064`). It gives the live-name index `varchar_pattern_ops` on #142 already, since without it the Postgres listing test under #142 below failed five runs of five alone; the index definition decides it, and the test passed five of five with it. It also makes a statement told of a caller's home read the grants once and not three times, with a counted test. That test is not in `resolved/140/tests/storage/database/test_grants_read.py`, so #140's merge keeps it by hand.
- **#148's first CI run was red on one leg**, `conformance (postgres 18)`, on one test of eight concurrent first makes that came with #135. [A spec](../2026-12-23-eight-first-makes-at-once-all-answer-on-every-postgres/spec.md) records it. The leg is run again.

- **#148 was squashed into `dev` at `7e0f3363`**, and the squash equals its branch. Every branch above was joined with it by `git merge -s ours`: #142 at `c23d1789`, #143 at `dea0f8cb`, #144 at `24ed0e6b`, #147 at `07ee4363` and #140 at `2103e231`.
- **Three corrections reached #142 from its pull request's own CI before the join**: `_newest_id` takes a table alone, since no caller passes an alias and the coverage gate failed at that branch; a test of the restated pieces holds the one read of the grants; and the plan test makes the name index last. That last change failed on PostgreSQL 15 to 17, where an index made over rows leaves the planner a row count. `787472f6` remakes the index before the first row; it passes on PostgreSQL 16 and still fails with the pattern operators taken off.
- **Two tests fail by timing and are not cured**: the 100 ms deadline in `tests/mcp_servers/test_views.py`, which a slow runner spends before the first open, and a fork beside the shell engine's first start, which can leave a child frozen. Both are on the tool stack's branches, and the second is on `dev` too.

- **#142 was squashed into `dev` at `e68ad3e7`**, and the squash equals its branch. #143 was joined with it at `86422fc8`, and #144 (`25d35178`) and #147 (`9038421b`) hold the branch below each.
- **Which squashes can follow each other with no join was tried with `git merge-tree`.** After #143's squash, #144 merges clean and so does #147; each result equals its branch. After #144's squash, #147 conflicts in three files, because it edits lines #144 adds: the `engines` job of `.github/workflows/test.yml` and two specs. After #147's squash, #140 conflicts in the seven files that hold a version number.
- **#144 is closed and #147 carries it.** #147's title and description name both changes, so #143 and then #147 are squashed back to back with no step between them.
- **#140 holds #147's branch**, at `56f76fbf`: the ten conflicts listed in [conflicts.md](conflicts.md), resolved as it says, schema 45, protocol 26, and `fault-settling-gate.patch`. Its tree equals the trial tree but for the six files corrected on the tool stack since the trial. It needs one join after #147's squash.
- **Three shell tests on `dev` fail by timing**: `test_a_child_forked_while_the_runtime_starts_makes_its_own` (two of five Python legs of one run on #143), `test_timeout_spends_what_each_script_it_starts_took` (one leg of the same run), and the 100 ms deadline tests of `tests/mcp_servers/test_views.py`. #144 and #147, which hold the same tests, were green on the same day.

The order after these changes is #143, #147, then #140 once its ruling is made and its join is pushed. The order before them was #148, #142, #143, #144, #147, #140. After each squash, the next branch runs `git merge -s ours origin/dev` once `git diff --quiet <the squashed branch's head> origin/dev` succeeds, and is pushed before it is merged. Without that join GitHub reports conflicts, since a squash hides the history the next branch holds.

## The state of each pull request

| Pull request | Branch | Head after the fixes | Verdict |
|---|---|---|---|
| #136 | `pin-sqlalchemy-below-2-1` | `8bc3fc2c` | Lands |
| #141 | `claude/vigilant-lamport-y4x8v4` | `e9bdc0d0` | Lands |
| #137 | `perf/google-drive-scale-performance` | `48fb53c2` | Lands |
| #138 | `perf/arch-1-grant-materialization` | `24a587ad` | Lands |
| #139 | `perf/arch-2-recursive-cte-traverse` | `34f5bc35` | Lands |
| #142 | `a-tool-is-a-file-a-grant-names-and-exec-runs` | `83ef6963` | Lands |
| #146 | `a-writer-beside-a-commands-first-touch-adds-no-statement` | `a1146f5d` | Held inside #142. Close it once #142 lands. |
| #143 | `spec-5-side-specs` | `9812ed2a` | Lands |
| #144 | `claude/bold-franklin-fj76za` | `8c0875c6` | Lands as code. It stays a draft until the ruling on a stored SQLite database is made. |
| #147 | `the-extension-builds-on-windows` | `35b80b02` | Lands |
| #140 | `perf/arch-3-path-ordered-search` | `a1bdee01` | Lands last, after the rulings listed under #140 below. |

Every branch holds `dev`'s tip and the fixed head of the branch below it. The fixes were checked on SQLite and in memory before each push. The Postgres legs ran in each pull request's CI, and on 2026-12-23 every check of all ten was green at the head named above. A pull request is merged only when its CI is green at that head.

## The order, and why

The order is #136, #141, #137, #138, #139, #142, #143, #144, #147, #140.

- **#136 and #141 first.** Each is small and stands alone. #136 holds SQLAlchemy below 2.1, which #142 relies on. #141 replaces `tests/conftest.py`'s thread check, which every later branch then merges once.
- **The first three of the performance stack next: #137, #138, #139.** After #139 `dev` stands at schema format 42 and Rust protocol 23.
- **Then the tool stack: #142, #143, #144, #147.** #142 sets schema 43 and protocol 24, and #143 sets 44 and 25. They keep the numbers they have today.
- **#140 last.** It also claims schema 43 and protocol 24 today. Landing last, it alone is renumbered, to schema 45, protocol 26 and index format 5.

The store check compares the number alone. Two changes that share a number would let a store written by one be opened by the other with no rebuild. That is why exactly one branch must be renumbered, and this order makes it the smallest one.

The second choice is the whole performance stack and then the tool stack. It needs #142 renumbered to 44 and 25 and #143 to 45 and 26 by hand, across more pins. The tool stack first is the worst order: every performance branch then conflicts with it in turn.

## How one stacked pull request is merged

A stack is squashed from the bottom. For a lower pull request L and the one above it, U:

1. Before L is squashed, U's branch must already hold L's final branch. It does today for every pair. If a commit is added to L, merge L into U again first.
2. Squash L into `dev`.
3. Check that the squash equals the branch: `git diff --quiet <L's head> origin/dev`. It must print nothing and exit 0.
4. On U's branch run `git merge -s ours origin/dev`, push, and retarget U to `dev`. This records that U already holds everything the squash brought.
5. If step 3 shows any difference, do not use `-s ours`. Merge `origin/dev` into U in the plain way and resolve.

Where two stacks meet, step 4 does not apply. The first merge of each stack onto a `dev` that holds the other is a real merge with real conflicts. Those are in [conflicts.md](conflicts.md).

## The faults a merge creates that git does not flag

Each is described in [faults.md](faults.md), with a patch beside it taken from a trial merge of all the final heads. Four are fixed at #142's merge and two at #140's. #143, #144 and #147 bring none.

- **A caller's home vanishes from Postgres reads.** #142 compiles the grant on a caller's own home and never stores it. From #138 on, Postgres statements read the stored grants themselves. Together, files in a caller's home that another caller owns drop out of `ls`, `glob`, `grep`, `search` and `traverse`. Nothing leaks, and SQLite is not affected. The fix goes into #142's first merge of a `dev` that holds #138.
- **Two changes share schema 43 and protocol 24.** See the order above. The second to land is renumbered by hand in the Rust binding, the Python seam and the test pins. Git reports no conflict on these lines.
- **A rebuild can reopen a closed storage.** #140's `settle_rebuilt` goes round the close gate #142 adds. The fix goes into #140's merge, with two tests.
- **The trash road loses its index.** #142 pins the read of deleted rows beneath a path to one index. #137 adds a second form of that statement, which SQLite uses, and the pin is not carried into it. A test fails until it is. Fixed at #142's merge.
- **A lookup through an alias raises.** #137 caches on a table's `info`. #142 calls the same function with an alias, which has none. The fault is loud, an `AttributeError`. Fixed at #142's merge.
- **One test's statement count is too high.** #137 reads two things in one statement, so a script's `exec` sends four statements and not six. The code is right and the test's number changes. Fixed at #142's merge.

## What each pull request needs before its merge

### #136, hold SQLAlchemy below 2.1

Nothing. The squash message must not carry the sentence "Nothing was run on 2.1" from an early commit: probes were run since, and the spec `agents/2026-12-23-vfs-runs-on-sqlalchemy-2-1/spec.md` on the branch records them.

### #141, the thread check

Nothing.

### #137, fewer statements for partial callers and a faster index build

Rulings, none blocking:

- The scan page is back at 256 rows. A page sized by bytes is the better design and changes behaviour. The benchmark gate will show `index_rebuild_full` about 18 round trips higher on the next Postgres comparison. Accept it or set the baseline again.
- `model_construct` was measured slower than `model_validate` for a stored row, 4.5 to 5.9 microseconds a row against 1.7 to 4.2. The spec `agents/2026-12-23-the-row-model-builds-every-stored-row/spec.md` on the branch holds the figures and takes the side of validating.
- The grant list still travels in each `grep`, scan and traverse statement on SQLite.

### #138, the membership closure

The review found, twice, a way for a revoked right to survive a membership removal when rows had been written by SQL. Both are fixed and pinned by tests. One case is left and recorded in the branch's spec: where SQL deleted both a nesting's membership row and its closure pair, removing a member of the lower group keeps the pair with the upper one.

Rulings: a second leg for the drift check; `grants(path)` and `holds` disagree past eight levels of nesting.

### #139, the traversal

Ruling: compared with the first change's result file, two benchmark rows read more blocks on PostgreSQL 16, `traverse_outbound_d3_gdrive_50` (365 to 570) and `traverse_outbound_d3_gdrive_250` (401 to 728). The cause is the one already accepted for the 1,000 row. They are not entered as accepted. Enter them in `bench/accepted.py` at 630 and 805, or leave that comparison red.

### #142, a tool is a file

The first merge onto a `dev` that holds #139 conflicts in nineteen files, and three more change with no conflict. [conflicts.md](conflicts.md) gives the rule for each, and [resolved/142/](resolved/142/) holds the finished text of each file.

Its Postgres leg may go red once on one test after the merge, `test_postgres_settles_a_listings_roads_in_work_that_follows_the_hidden_directories`: it failed one run in four in the trial, on a planner tie that #143's index change is the likely cure for. Run the leg again.

Rulings, none blocking the merge:

- **What a caller can leave on an open root.** A file system starts with its root open. A caller can then grant itself rights, set postures, and create files it owns, and all three outlive the host closing the root. Beneath `/mcp` such a right runs a connected server's tools on the host's credential. The pages now tell a host how to find and clear each by hand. The product change is specified in [the open-root spec](../2026-12-23-a-host-that-closes-its-root-leaves-no-earlier-caller-standing-in-it/spec.md). It is a draft, not reviewed, written against #142's head; three of its links resolve only once #142 is on `dev`. Its main rule: beneath `/mcp` only the system changes rights, and elsewhere a rights change needs `read_write` from a grant and never from a posture. Tried in process on SQLite, the first rule fails no test and the second fails 48 tests in 11 files. Starting every file system closed was also tried and failed at least 887 tests, so the spec keeps the open start and adds a warning.
- One caller's 403 from a connected server blocks other callers of that server, and a reply is read whole with no bound on what it decompresses to.
- A nested script shares no memory budget with its line: one line may hold `hop_budget` + 1 shells, about 1.1 GiB at the defaults. The shell reference now says so.
- The 32 tool places and the line turns have no share per caller.
- The description's list of words a tool's input counts must name the cases that now count differently: a word that begins as JSON, and repeated keys.

### #146

Close it without merging once #142 has landed.

### #143, the side specs

Rulings:

- A hidden path answers as an absent one only where the caller's level is `none` at both. A posture of `none` on one name inside a directory the caller can use is detectable: `write` answers `permission_denied`, and a caller with no name gets `unauthenticated`. The pages now say so. To hide a name, close the directory that holds it.
- Statement counts differ between a hidden and an absent path for a named caller, 10 against 8 for `read`, `stat` and `ls`. This is outside what the non-leak promise covers today.
- The older `docs/` tree still says a hidden path answers exactly as a missing one, at `docs/how-to/share-a-folder-with-grants.md:48` and `docs/reference/glossary.md:31`.

### #144, programs

It is a draft and should stay one until the first ruling here is made.

- **A stored SQLite database can lose another caller's save.** Two ways in are recorded, with a cure, in `agents/2026-12-22-a-stored-sqlite-database-keeps-another-callers-save-and-is-never-stored-half-changed/spec.md` on the branch.
- The exact pin `wasiverse==0.1.1`.
- A posture of `read` at `/bin` opens `python3` and `perl` to every caller.
- A refused save is not shown in `vfs sh`.
- Program places have no share per caller.

The description says the application chooses which verbs the door offers. The code does not do that, and the corrected description says what it does.

### #147, the extension builds on Windows

Nothing blocks it. The Windows wheel is broken on `dev` and `main` today, and #147 is the last of its stack. A release cut before the stack lands needs the build fix alone: [windows-release.patch](windows-release.patch) applies to `dev` at `29591618` and touches `publish.yml`, `crates/vfs-core/Cargo.toml`, `Cargo.lock` and three pages.

### #140, chunks numbered in path order

It is merged last and renumbered. Its merge onto a `dev` that holds the tool stack conflicts in ten files, seven of them numbers, and two more change with no conflict. [conflicts.md](conflicts.md) lists them, and [resolved/140/](resolved/140/) holds the finished text of each.

Rulings to make before it lands:

- **What a search pays for files overwritten since the last rebuild.** One stale row stands for each. A search's engine steps rise from 31,600 to 233,700 to 2,051,600 at 0, 1,000 and 10,000 overwrites. The nightly batch of the reference deployment leaves up to a million such rows until the rebuild. The spec `agents/2026-12-19-a-directory-move-or-trash-is-one-stale-row-for-its-whole-subtree/spec.md` on the branch holds the figures and three ways past it.
- **A hidden document moves a visible row's score.** Document frequencies are counted over the whole corpus.
- `ix_vfs_lex_df_term` was measured to cost more than it saves.
- A topology write can keep its stale record through the seal on Postgres. The spec `agents/2026-12-23-a-topology-write-keeps-its-stale-record-through-the-seal/spec.md` gives three remedies.
- A file overwritten with text too short to index keeps lending its old numbers. `dev` behaves the same. The spec `agents/2026-12-23-a-file-overwritten-with-text-no-index-takes-stops-lending-its-old-numbers/spec.md` holds a working change and its test.
- The vector leg sorts in full for a partial caller on Postgres.

## What the trial merge ran

All ten final heads were merged in one local tree, with the six patches applied. The tree stood at schema 45, protocol 26 and index format 5.

- `ruff check`, `ruff format --check`, `ty check` and `uv lock --check` passed.
- On SQLite and in memory every test of the suite ran, in six slices: 17,013 passed and 20 were skipped. The one failure was the statement count that `fault-exec-statement-count.patch` corrects; its file passed once corrected.
- The real programs, 150 tests, passed. The docs fences, 48, passed.
- On PostgreSQL 16.16 with pgvector 0.8.0, through asyncpg: 1,705 passed. Five durability tests failed because the trial's server ran with `fsync=off`; their file passed with it on.
- #142's step alone was also run: 2,578 passed on SQLite and 412 on Postgres, with the one failure named under #142 above.
- The home fault was confirmed on that Postgres: without `fault-home-grant.patch` the files are missing.

Not run: PostgreSQL 15, 17, 18 and 19, the psycopg legs, Python other than 3.13, `cargo test`, coverage, `scripts/ci.sh`, `scripts/docs.sh check`, the benchmarks, and the tests at #143's, #144's and #147's steps. Each pull request's CI covers these at its own merge.

Two smaller things the trial left open: the benchmark never exercises homes, and a walk may leave out an `fs` edge between an expanded node and a kept `/.vfs` node, which was read in the code and not run.

## Across all of them

- The `test (3.13)` job ran 35.8 minutes on `dev`, 47.8 on #142 and 50.9 on #147, against a limit of 60. It needs to be split before more tests land.
- `AGENTS.md` says the pull request workflows take about twenty minutes. They take about fifty.
- Four remote branches hold work with no pull request: `claude/pensive-pasteur-uxfqb3` (#139 and thirteen document commits), `a-files-history-is-complete-and-a-write-is-safe`, `claude/optimistic-planck-2wc8y1` and `claude/relaxed-volta-6rlm4w`. `claude/determined-fermat-ed3zl3` equals #146's head.
- The corrected title and description of each pull request are in [descriptions/](descriptions/). Most descriptions as they stand state something that is false at the final head.

## One line

Merge #136, #141, #137, #138, #139, #142, #143, #144, #147 and then #140, apply the six patches of [faults.md](faults.md) at the two merges it names, and close #146.
