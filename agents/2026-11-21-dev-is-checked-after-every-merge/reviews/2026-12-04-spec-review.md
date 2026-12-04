# Spec review: `dev` is checked after every merge

Reviewed: [the spec](../spec.md), at commit `481cec38` on `dev` (`bd9bc4d1`), SHA-256 beginning `d874ccec97c7`, by a reader that did not write it, at reduced depth. Read with it: the six workflows under [.github/workflows/](../../../.github/workflows/), [scripts/ci.sh](../../../scripts/ci.sh), [AGENTS.md](../../../AGENTS.md) sections Tooling and Git workflow, [how we work](../../../documentation/maintainers/how-we-work.md), `size_faults` at `tests/lint/test_code_shape.py:238` and its test at `tests/lint/test_code_shape.py:521`, [the spec template](../../templates/spec.md) and [the review template](../../templates/review.md). Not read: any summary of the spec, any account of how it was written, any expected verdict. Probes run: `git log --merges --first-parent origin/dev` showed pull requests 19 to 27 merged as merge commits between 07:21 and 07:34 on 2026-11-21, and pull request 29 (`dev-is-green-after-the-merges`, an ancestor of `dev`) merged at 10:06; `gh api repos/ClayGendron/vfs` showed a public repository owned by a user, with merge commits, squash and rebase all allowed; `gh api .../actions/runs?branch=dev` showed 0 runs on `dev`; `grep -n concurrency .github/workflows/*.yml` showed one group, `pages` in `deploy-docs.yml`, with `cancel-in-progress: false`. The box was 30 minutes, since the spec touches workflows; every step was reached, at reduced depth. Not reached: GitHub's notification settings, and a live run of any workflow.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1 holds: READ, `test.yml`, `test-dialects.yml`, `lint.yml` and `docs-site.yml` each carry `push: branches: [main]` and an unfiltered `pull_request`, so adding `dev` to the push branches with the same `paths` gives every pull-request workflow a run on `dev`; `publish.yml` and `deploy-docs.yml` run on no pull request and stay out.
2. Decision 2 does not hold as written: READ, a `concurrency` block sits at the workflow level and applies to every event the workflow runs on, so "the push runs on `dev` share a group" leaves the group key undecided, and a fixed key would also queue or cancel pull-request runs and runs on `main` (H1).
3. Decision 3 is a merging rule for people, not CI; INFERRED, it belongs on the Maintainers page and needs no build beyond the sentence there.
4. Decision 4 is a merging rule for people, not CI; INFERRED, as decision 3.
5. Decision 5 is a change to what `tests/lint` holds, independent of CI, and is listed under Choices to confirm with no ruling (M1).
6. Decision 6 is already true on the page: READ, [how we work](../../../documentation/maintainers/how-we-work.md) section Branches step 6 says the pull request is squashed; EXECUTED, pull request 58 still merged as a merge commit (`bd9bc4d1`), and the repository allows merge commits, so the rule is held by no setting; changing the repository's merge settings is an owner's act on GitHub and outside a workflow change (L2).

## Acceptance criteria, countable as written

1. Push runs on `dev`: countable after merge only, by `gh api repos/ClayGendron/vfs/actions/runs?branch=dev&event=push` returning a run of each workflow whose `paths` the merge touched; before merge, the countable part is the `on:` block of each of the four files naming `dev` and the YAML parsing (L1).
2. Cancellation of an older push run on `dev`: countable after merge only, as the conclusion `cancelled` on the older run; the spec's three trivial pull requests merged in a row are one way, and the next batch of real merges is a cheaper one (L1).
3. Decision 5's test: countable as written, but it belongs to the cut of M1.

## The diagram and the scope

- Diagram: none needed; INFERRED, the change is the `on:` and `concurrency:` blocks of four YAML files and touches no architecture page.
- Scope: not one landing as written; READ, it holds a workflow change and a lint rule change (`size_faults`), each green on its own; the cut is in M1.
- Depends on: none; READ, the fix of the 2026-11-21 red (`dev-is-green-after-the-merges`, pull request 29) is merged into `dev`.

## Scale and the production posture

- Nothing grows with input in the product: no statement, loop or structure in `src/` changes. The CI cost rides on merges to `dev`: one run of each matched workflow per batch of merges with decision 2, one per merge without it; EXECUTED, the repository is public, so standard runners cost no minutes, and the cost is runner queue time only.

## Constitution and AGENTS.md checks

- Primitives: none of the five is touched, and no sixth is added.
- Articles touched: none; the change is CI configuration and a Maintainers sentence.
- AGENTS.md: the Git workflow rule "a person presses merge, always" and "nothing is committed to `dev` or `main` directly" hold, since a push run never gates a merge (INFERRED: a `push` run attaches to the commit on `dev`, not to any pull request, so it is no required check). The Tooling line "the other matrix legs ... are CI's job on every push" is false today, since a work branch's push runs nothing until a pull request exists (L3).

## Premortem

1. The concurrency block, written with one fixed group, made a second pull request's run wait behind the first, or a push to `main` cancel a run on `dev`: H1.
2. A push run on `dev` was cancelled by a later merge whose own run then skipped the workflow by its `paths` filter, so a broken commit was never checked: INFERRED and refuted, since a run is cancelled only when a newer run of the same workflow starts in the same group, and that newer run checks a tree that holds the older commit; listed under Checked and found clean.
3. The lint ratchet rule changed in the same landing and drew a review of its own, holding up the CI change: M1.

## Findings, most severe first

1. **H1. The concurrency group key is undecided and would reach pull requests and `main`** ([Decisions](../spec.md#decisions), decision 2): a workflow-level `concurrency` block governs every event, and the spec names no key. Consequence if built: a fixed key such as the workflow name queues or cancels pull-request runs and runs on `main`. Fix text: "The group is `${{ github.workflow }}-dev` for a push to `dev` and `${{ github.workflow }}-${{ github.run_id }}` for every other run, which is unique and so changes nothing for a pull request or `main`; `cancel-in-progress` is `true`."
2. **M1. The spec is two landings** ([Decisions](../spec.md#decisions), decision 5, and [Choices to confirm](../spec.md#choices-to-confirm), choice 1): the ratchet rule in `tests/lint/test_code_shape.py:238` is a change to what the lint holds and is independent of CI. Closes with: decision 5 cut to a spec of its own, and the strict ratchet left as it is here, since a red `dev` from it is now seen within one run.
3. **L1. The hand check costs three pull requests** ([Tests](../spec.md#tests)): Fix text: "Before merge, the four files parse as YAML and each `on.push.branches` holds `dev`. After merge, the first batch of merges is read with `gh api repos/ClayGendron/vfs/actions/runs?branch=dev&event=push`: every run but the last of each workflow is `cancelled` or finished, and the last runs to its end."
4. **L2. Decision 6 is already on the page and held by no setting** ([Decisions](../spec.md#decisions), decision 6): Fix text: "Squash is already the rule in `how-we-work.md`; the repository still allows merge commits, and turning them off in the repository's settings is an owner's act, left as it is here."
5. **L3. Two sentences describe how CI runs and are stale** ([What the docs must say](../spec.md#what-the-docs-must-say)): `how-we-work.md`, under Still to settle, says "`dev` does not exist yet, and the gate on a pull request needs the workflows to run on pull requests to `dev`", which is false (READ, `dev` exists and `pull_request` carries no branch filter); AGENTS.md Tooling says the other legs run "on every push". Fix text: "The Still to settle line on GitHub is removed, and AGENTS.md says the other legs run on every pull request and every push to `dev` and `main`."
6. **L4. One fact in The problem is loose** ([The problem](../spec.md#the-problem)): "None has a `concurrency` group" holds of the four workflows, not of all six. Fix text: "None of the four has a `concurrency` group; `deploy-docs.yml` has one, `pages`, which never cancels."

## Checked and found clean

The four workflows and their triggers, the absence of any run on `dev`, the dates and order of pull requests 19 to 27, the fix of the red in pull request 29, the merge queue's absence for a user-owned repository, the refusal to gate merges on `dev` (a push run is no required check), and premortem 2 (a cancelled run is always replaced by a newer run of the same workflow whose tree holds the older commit) were read or run and hold.

## Disposition

1. H1: fixed: decision 2 now names the group key, `${{ github.workflow }}-dev` on a push to `dev` and the run's own id otherwise, with `cancel-in-progress: true`. READ, confirmed.
2. M1: fixed: decision 5 is cut, the ratchet is left strict here under Left as it is, and its change is a draft of its own at [the ratchet spec](../../2026-12-04-the-line-ratchet-refuses-only-growth/spec.md). READ, confirmed.
3. L1: fixed: Tests carries the fix text. READ, confirmed.
4. L2: fixed: decision 6 is moved to Left as it is with the fix text. READ, confirmed.
5. L3: fixed: What the docs must say names both sentences. READ, confirmed.
6. L4: fixed: The problem carries the fix text. READ, confirmed.

## Verdict

Not yet: H1, the concurrency group key undecided; M1, two landings in one spec. On the draft beginning `d874ccec97c7`.

2026-12-04, re-read on the amended draft: Fit to build: the group key is decided and scoped to pushes to `dev`, the lint change is cut to its own spec, and every Low is written in.
