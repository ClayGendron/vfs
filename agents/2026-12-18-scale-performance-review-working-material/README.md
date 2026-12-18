# Working material of the scale performance review, and the state it was left in

Written on 2026-12-18. This directory keeps the briefs given to each builder, reviewer and fixer of the scale performance stack, verbatim, so that the same pipeline can be continued. A brief is a prompt and is addressed to its reader; nothing else here is. The findings themselves are not here: they are the review records under `agents/2026-12-16-google-drive-scale-performance/reviews/` and the specs named below.

## The pipeline the briefs belong to

One builder works alone on a quiet machine, then one reviewer that did not write the change reads the diff and runs its own probes, then one fixer repairs what the review found, then the branch is pushed and the next change starts. `briefs/BUILD_BRIEF_*`, `REVIEW_BRIEF_*` and `FIX_BRIEF_*` are those three roles for each change; `REDESIGN_BRIEF_138.md` and `PRIORART_BRIEF.md` are the redesign of the stored-grants change and its prior-art study. The briefs name scratch paths and local servers of the machine they ran on, which no longer exist; the scripts they produced are kept under `reviews/repro/`.

## The branches at the close of 2026-12-18

| Branch | Pull request | Head | State |
|---|---|---|---|
| `perf/google-drive-scale-performance` | 137, into `dev` | `8ec2fb58` | Reviewed and repaired; every check green. |
| `perf/arch-1-grant-materialization` | 138, onto 137 | `1b55afef` | Redesigned as grants read through the principal closure, schema 42. Reviewed as landing; every check green. Its title and description still describe the stored-rows design. |
| `perf/arch-2-recursive-cte-traverse` | 139, onto 138 | `fced7269` | Rebuilt as the smaller change to the level-by-level walk, schema 42. Reviewed as landing; the strict benchmark gate passes on both engines with 11 entries accepted on review. The run on `fced7269` had not finished; `5402f88e`, the same code, was green on 12 of 13 checks and red on `test (3.13)` at the documentation examples step, a flake written as a spec. Its title still describes the recursive statement and schema 43. |
| `perf/arch-3-path-ordered-search` | 140, onto 139 | `6f672981` | Another builder's. Reviewed only. It is schema 44 on a base it expects at 43; pull request 139 is now at 42, so it must merge its base and renumber. |
| `claude/pensive-pasteur-uxfqb3` | none | this branch | The three changes above merged into one branch, with the specs below. |

## What the reviews left, each a spec

Under `agents/`, each `spec.md`:

- `2026-12-17-a-transaction-pooler-in-front-of-postgres-is-served-or-refused-in-words`: no side taken; waits for a ruling.
- `2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired`: pull request 140; no side taken.
- `2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants`
- `2026-12-17-the-engines-worker-pool-is-sized-by-the-host`
- `2026-12-17-the-scale-benchmark-measures-a-search-after-writes-and-the-default-traversal`: holds the gate's open rules, among them judging a merged flight on modelled time (which removes the 11 entries) and measuring the first change's base again on a snapshot built like the second's (which removes the two `glob` entries accepted for now).
- `2026-12-17-a-listing-drops-its-hidden-children-in-the-statement`
- `2026-12-17-tree-and-search-on-postgres-cost-what-they-return-before-the-store-is-analyzed`
- `2026-12-17-the-rights-cache-is-bounded-by-what-it-weighs`
- `2026-12-17-a-traversal-sends-fewer-statements-and-ships-what-it-shows`: built and reviewed; holds what was not built (the cut at `limit` in SQL, a cheaper hop from a much-linked node).
- `2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan`: on `dev` already; one measured statement reads 52 times the blocks from its sixth call on a connection.
- `2026-12-18-the-embed-tests-pass-when-coverage-measures-one-module`
- `2026-12-18-the-documentation-examples-leave-no-thread-running-when-a-page-closes`: the flake that reddens `test (3.13)`.

## What is left, in order, to bring pull request 140 to a state that can merge

Pull request 140 is `perf/arch-3-path-ordered-search` at `6f672981`. Its review, [2026-12-17-code-review-path-ordered-search.md](../2026-12-16-google-drive-scale-performance/reviews/2026-12-17-code-review-path-ordered-search.md), found no leak and right answers, and its verdict is that it does not land yet. Its spec is `agents/2026-12-16-google-drive-scale-performance/specs/path-ordered-chunk-ordinals-for-search.md`.

1. **Confirm pull request 139.** The run on `fced7269` was still going when this was written. `test (3.13)` red at the documentation examples step, with an aiosqlite worker thread and `Event loop is closed`, is the known flake: the failed job is run again by a person, and nothing is pushed to make it run.
2. **Repair the documentation examples flake**, on a branch of its own off `dev`, from `agents/2026-12-18-the-documentation-examples-leave-no-thread-running-when-a-page-closes/spec.md`. It is small, and it reddens any branch of the stack at random.
3. **Bring pull request 140 onto its new base.** It was built on pull request 139 at `828dd075`, which held the recursive one-hop statement and covering edge indexes at schema 43. Pull request 139 now holds neither and is at schema 42. Merge `origin/perf/arch-2-recursive-cte-traverse` into the branch (a merge, never a rebase or a forced push); the result holds none of the one-hop statement, its gate, its tests or the covering indexes; `SCHEMA_FORMAT_VERSION` goes from 44 to 43; the benchmark snapshot is built again for that number.
4. **Add the benchmark front that searches after a write**, decision 1 of `agents/2026-12-17-the-scale-benchmark-measures-a-search-after-writes-and-the-default-traversal/spec.md`, test first. The review's main finding cannot be seen by the benchmark without it, and the repair cannot be shown without it.
5. **Get the ruling the repair waits on.** `agents/2026-12-17-the-statistics-a-callers-search-is-scored-under-are-ruled-before-the-chunk-numbering-is-repaired/spec.md` takes no side. It is a ruling of the person directing the work, asked for before the numbering is repaired.
6. **Repair the review's findings, tests first.** In the order of the record: (1) a search reads the whole stale-number table, about three rows for every file changed since the last full rebuild, whatever the caller may see: the cost must follow what the caller's search returns, not the day's writes; (2) the rebuild holds every covered path in memory, 265 MB at 1,000,000 files: bounded memory, and never a declared ceiling; (3) the stale-number write on a restore into another folder guards a leak and has no test; (4) one row for every file the caller owns outside its grants reaches the client on every search; (5) a write that changes no answer; (6) the fast paths run only between a full rebuild and the first partial pass; (7) bytes received by a ranked search grow with the caller's grants; (8) the two points left open. Where a finding's remedy would change behaviour or the design, it comes back as a report before it is built.
7. **Review and fix, then push.** One fresh reviewer that did not write the repair, given the diff and the spec; one fixer for what it finds; the record under `reviews/`, its scripts under `reviews/repro/`. The strict benchmark gate is run on both engines against pull request 139's result file `08047ac4`, and a failing line is a question for the person directing the work, never an entry added unasked. The pull request's checks are the gate: every Python version, every PostgreSQL version, lint and the docs site.
8. **Last.** The titles and descriptions of pull requests 138, 139 and 140 describe designs since replaced; they are edited only when asked. The stack merges bottom first, 137 into `dev`, then each next one onto `dev`, and a person presses merge.

What the work needs on a fresh machine: PostgreSQL 16 with pgvector 0.8 and `pg_stat_statements`, PostgreSQL 15 and 17 to 19 from `docker/compose.test.yml` for the plans, and a Linux kernel checkout for the benchmark's corpus (`bench/README.md` names the commit and the commands).

## Not done

- Nothing was posted to GitHub as a comment, and no pull request title or description was edited.
- No pull request was merged or marked ready by this work.
