# `dev` is checked after every merge

A draft, written on 2026-11-21, checked against `dev` at `bd9bc4d1` and amended on 2026-12-04 to answer [its review](reviews/2026-12-04-spec-review.md), whose standing verdict is Fit to build. It is built; see As built.

## The outcome wanted

A morning's green pull requests are reviewed and merged one after another, in order, with no wait for CI between merges. `dev` is checked once the merges are done, a red `dev` is seen within one run, and it is made green by a follow-up pull request. A merge is never blocked by a check on `dev`.

## The problem

On 2026-11-21 nine pull requests, 19 to 27, merged into `dev` within fifteen minutes, between 07:21 and 07:34. Each had passed its checks alone. Before most merges, `dev` was merged into the branch with GitHub's "Update branch", which started a new run, and the pull request was merged while that run was still going or after it had failed. Nothing ran on `dev` afterwards, so `dev` stayed red with no check saying so.

Three tests were red. Two were the line ratchet in `tests/lint/test_code_shape.py`: it refuses a file that holds fewer lines than its entry in `tests/lint/allowlist.py`, and several branches each shrank `base.py`, `backend.py` and `engine.py` and each lowered or kept the same entry, so once all had merged, the files were below their entries. The third was a real clash: the cancellation sweep of pull request 27 wrote the same body at every cut, and pull request 22 made such a write `unchanged`. The branch `dev-is-green-after-the-merges`, merged as pull request 29, fixed all three.

Two facts make this happen, both true on `dev` at `bd9bc4d1`.

- **No workflow runs on a push to `dev`.** `test.yml`, `test-dialects.yml`, `lint.yml` and `docs-site.yml` run on a push to `main` and on a pull request to any branch. The Actions API lists 0 runs on `dev`.
- **No workflow cancels a run that a newer commit replaces.** None of the four has a `concurrency` group; `deploy-docs.yml` has one, `pages`, which never cancels.

Gating every merge on the state of `dev` is not taken. A rule that a branch be up to date with `dev` before it merges makes each of ten merges wait for one more full run, about forty minutes of waiting for a morning's ten. GitHub's merge queue, which tests the combined state without a person waiting, serves repositories that belong to an organization, and this one belongs to a user.

## Decisions

1. **Every workflow that runs on a pull request also runs on a push to `dev`,** with the same `paths` filter. `dev` is added to the `push.branches` list beside `main` in `test.yml`, `test-dialects.yml`, `lint.yml` and `docs-site.yml`; no new workflow is added, so the checks on `dev` are by construction the checks a pull request runs.
2. **The push runs on `dev` share a `concurrency` group per workflow that cancels a run in progress.** The group is `<workflow name>-dev` for a push to `dev` and `<workflow name>-<run id>` for every other run, written as `${{ github.event_name == 'push' && github.ref == 'refs/heads/dev' && format('{0}-dev', github.workflow) || format('{0}-{1}', github.workflow, github.run_id) }}`, with `cancel-in-progress: true`. A run id is unique, so a pull request's run and a run on `main` are in a group of their own and behave as before. Ten merges in a row then run each workflow in full once, on the last of them, and not ten times. A run is cancelled only when a newer run of the same workflow starts on `dev`, and that newer run checks a tree that holds the older commit, so no merge goes unchecked. A red run names the commit it ran on, and the follow-up finds which merge broke it. Removing the block undoes the choice.
3. **A pull request is merged when its own checks are green when it is reviewed.** "Update branch" is pressed only when GitHub reports a conflict. A run on a branch that `dev` was merged into is not waited for.
4. **A red `dev` is fixed by a follow-up pull request,** and nothing else is merged on top of a red `dev` that the fix would conflict with. The fix is the first work of the next session, guided or autonomous.

## Cost

One full run of each workflow whose `paths` a batch of merges touched, cancelled down from one per merge. The repository is public, so standard runners cost no Actions minutes; the cost is queue time beside the pull requests' own runs. A red `dev` lasts from the last merge of a batch until the follow-up lands, which on 2026-11-21 would have been one small pull request.

## Left as it is

- **The line ratchet stays strict.** A file below its entry in `tests/lint/allowlist.py` still fails. Two branches that each shrink the same file still make `dev` red once both land, and that red is now seen within one run on `dev` and fixed by the follow-up of decision 4. Loosening the ratchet to refuse only growth is a change to what the lint holds, independent of CI, and is drafted on its own in [the ratchet spec](../2026-12-04-the-line-ratchet-refuses-only-growth/spec.md).
- **Squash is already the rule.** `how-we-work.md`, section Branches, step 6, says a pull request is squashed. The repository still allows merge commits, and pull request 58 merged as one (`bd9bc4d1`); turning merge commits off in the repository's settings is an owner's act on GitHub, outside a workflow change.
- **`main`, and the publish and deploy workflows.** `main` is already checked on every push; `publish.yml` and `deploy-docs.yml` run on no pull request.

## Tests

The workflows have no test in `tests/`. Before merge: the four files parse as YAML, and each `on.push.branches` holds `dev` and `main`. After merge: the first batch of merges is read with `gh api "repos/ClayGendron/vfs/actions/runs?branch=dev&event=push"`; every run but the last of each workflow is `cancelled` or finished, and the last runs to its end. A pull request's run in the same window is not cancelled.

## Scope

In: the `on:` and `concurrency:` blocks of `test.yml`, `test-dialects.yml`, `lint.yml` and `docs-site.yml`; the "Branches" and "Still to settle" sections of `documentation/maintainers/how-we-work.md`; one sentence of AGENTS.md's Tooling section. Out: `main`, the publish and deploy workflows, the line ratchet (its own spec), the repository's merge settings, and any rule that gates a merge.

## What the docs must say

- `how-we-work.md`, under "Branches": a pull request is merged when its own checks are green, in the order it was reviewed, without "Update branch" unless there is a conflict; every push to `dev` runs the checks, and a newer push cancels an older run; a red `dev` is fixed by a follow-up pull request before anything that conflicts with the fix is merged.
- `how-we-work.md`, under "Still to settle": the line saying `dev` does not exist yet and the gate needs the workflows to run on pull requests to `dev` is removed, since `dev` exists and `pull_request` carries no branch filter.
- AGENTS.md, Tooling: the other matrix legs run on every pull request and every push to `dev` and `main`, not on "every push".

## Not checked

- Whether GitHub can be told to notify the owner of a failed push run on `dev` only, and not of the cancelled ones.
- A live run: a `push` trigger on `dev` fires only once this change is on `dev`, so the cancellation and the run on the last merge are seen after merge, as Tests says.

## As built

Built on 2026-12-04 on the branch `dev-is-checked-after-every-merge`, cut from `dev` at `bd9bc4d1`.

- `test.yml`, `test-dialects.yml`, `lint.yml` and `docs-site.yml`: `push.branches` is `[main, dev]`, the `paths` lists are unchanged, and each gains the `concurrency` block of decision 2, under a two-line comment, between `on:` and the next top-level key.
- `documentation/maintainers/how-we-work.md`: Branches gains the merging rules of decisions 3 and 4 and the sentence on push runs; the stale "Still to settle" line on GitHub is removed.
- AGENTS.md, Tooling: "CI's job on every push" reads "CI's job on every pull request and every push to `dev` and `main`".
- Checked before merge: the six workflow files parse with PyYAML 6.0.3, and each of the four lists `main` and `dev` under `push.branches` with the decision 2 group; `tests/lint` passes. Not checked before merge: `actionlint`, which is not installed; any run on `dev`, which needs the change on `dev`.

## One line

Green pull requests are merged in order with no wait, every push to `dev` runs the pull-request checks once per batch, and a red `dev` is fixed by a follow-up.
