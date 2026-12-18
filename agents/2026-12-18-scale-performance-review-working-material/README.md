# Working material of the scale performance review, and the state it was left in

Written on 2026-12-18. This directory keeps the briefs given to each builder, reviewer and fixer of the scale performance stack, verbatim, so that the same pipeline can be continued. A brief is a prompt and is addressed to its reader; nothing else here is. The findings themselves are not here: they are the review records under `agents/2026-12-16-google-drive-scale-performance/reviews/` and the specs named below.

## The pipeline the briefs belong to

One builder works alone on a quiet machine, then one reviewer that did not write the change reads the diff and runs its own probes, then one fixer repairs what the review found, then the branch is pushed and the next change starts. `briefs/BUILD_BRIEF_*`, `REVIEW_BRIEF_*` and `FIX_BRIEF_*` are those three roles for each change; `REDESIGN_BRIEF_138.md` and `PRIORART_BRIEF.md` are the redesign of the stored-grants change and its prior-art study. The briefs name scratch paths and local servers of the machine they ran on, which no longer exist; the scripts they produced are kept under `reviews/repro/`.

## The branches at the close of 2026-12-18

| Branch | Pull request | Head | State |
|---|---|---|---|
| `perf/google-drive-scale-performance` | 137, into `dev` | `8ec2fb58` | Reviewed and repaired. Its `conformance (postgres 18)` check reads cancelled and needs the failed job run again. |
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

## Not done

- Nothing was posted to GitHub as a comment, and no pull request title or description was edited.
- No pull request was merged or marked ready by this work.
