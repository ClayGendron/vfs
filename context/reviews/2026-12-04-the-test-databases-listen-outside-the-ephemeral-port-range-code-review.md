# Code review of The test databases listen outside the ephemeral port range

Reviewer: Claude Opus 5.5, a fresh sub-agent of the author's session; not the author. The declared contract is [The test databases listen outside the ephemeral port range](../../agents/2026-12-04-the-test-databases-listen-outside-the-ephemeral-port-range/spec.md); the spec states it was not reviewed before it was built, so no spec review sits beside it. The range is `8eb140cd..cd4ef6fa`, one commit, and the tree was clean at `cd4ef6fa`. Re-run: `docker compose -f docker/compose.test.yml --profile every-version config` (all five services render, published 15415 to 15419, target 5432); `tests/lint/test_code_shape.py::test_the_test_databases_listen_below_the_ephemeral_range_on_one_rule` and `tests/scripts/test_check_release_tag.py::test_the_dialect_workflow_runs_every_tested_postgres_version_on_its_own_compose_service`, both passing; six mutants against both tests; `ruff check`, `ruff format --check` and `ty check` on the changed test files, all at zero; `uv run pytest tests/lint -q -n 2` with this file in place. Not run: `scripts/ci.sh`, the whole suite, any engine leg, and the dialect workflow itself, which only the pull request runs. Method: one reviewer, lenses in order, scaled to a configuration change with one lint test. Box: 15 minutes, finished inside it. EXECUTED means I ran it; READ means I read the file cited; INFERRED means my reasoning.

## Scope

- `cd4ef6fa` The test databases listen on 15400 plus their Postgres version, below the ephemeral range

The diff touches `.claude/skills/db_test/SKILL.md`, `.github/workflows/test-dialects.yml`, the spec, `context/standards/testing.md`, `docker/README.md`, `docker/compose.test.yml`, `tests/lint/test_code_shape.py` and `tests/storage/test_named_storages.py`: 8 files, 70 insertions, 33 deletions. No module of `src/vfs` is touched. No drift.

## Acceptance criteria against evidence

- "A CI job that starts a test database never fails because its host port is already taken by an outgoing connection of the runner": met in mechanism, EXECUTED. Every published port is 15415 to 15419, below 32768, pinned by `test_the_test_databases_listen_below_the_ephemeral_range_on_one_rule`; the CI run itself is not reached here, and the workflow's own `paths` filter includes `docker/compose.test.yml` and the workflow, so the pull request runs all five rows (READ).
- "Each host port is 15400 plus the Postgres major version": met, EXECUTED; the compose render shows 15415, 15416, 15417, 15418 and 15419 against images pg15 to pg19, and the new test asserts the rule per service.
- "Every place that names a port changes in the same commit": met, EXECUTED; `git grep -nE '5431[5-9]|54320'` over tracked files outside `context/research/`, `context/reviews/`, `context/specifications/` and `agents/` finds only hash substrings in `uv.lock` and a binary under `context/research/studies/`. A grep for port-shaped numbers in `scripts/`, `tests/`, `.github/`, `docker/`, `documentation/`, `docs/`, `README.md`, `AGENTS.md`, `.claude/skills/` and `context/standards/` finds only the new ports, the containers' 5432, and unrelated numbers (SQLSTATE `54000`, `localhost:1`, `localhost:3900` in a ranking fixture).
- "`tests/lint` gains a check that every host port published in `docker/compose.test.yml` is below 32768 and is 15400 plus the major version its image names, and that the workflow's matrix names the same port for each service": met, EXECUTED; the test goes red on the base compose file and workflow (`postgres publishes 54320, inside the ephemeral range`) and green at the tip. Its agreement half collapses duplicate rows; see L1.
- "Out: the containers' own port, 5432": met, EXECUTED; every service's `target` is 5432 in the render.

## Findings, most severe first

- L1 (Tests, gap; Ownership, duplication) The new test's agreement check reads one row per service, `tests/lint/test_code_shape.py:643`: `named = {row["service"]: int(row["port"]) for row in rows}` keeps the last row for each service, so a second matrix row for `postgres` naming 15420, placed before the original, passes the new test (mutant M4b, EXECUTED), though the docstring promises "each CI matrix row names that same port". The suite still catches it today through `tests/scripts/test_check_release_tag.py::test_the_dialect_workflow_runs_every_tested_postgres_version_on_its_own_compose_service`, which already checks every row's port against the compose file. That is also why this is Low and not a survived mutant. The gap matters because the spec's later change will add a second driver row per service and will have to edit that older test's version list. Fix text: replace the last two lines of the test with `assert {row["service"] for row in rows} == set(published), f"the workflow's matrix services disagree with the compose file's {sorted(published)}"` followed by `for row in rows:` and `    assert int(row["port"]) == published[row["service"]], f"the workflow's row {row} disagrees with the compose file's {published}"`.
- L2 (Contract, stale prose) `docker/README.md:36`: the sentence "Host ports are offset from 5432 so a container never collides with a Homebrew or Postgres.app install already holding the default port." describes the old 543xx layout; the ports are no longer an offset from 5432. Fix text: replace it with "No host port is 5432, so a container never collides with a Homebrew or Postgres.app install already holding the default port."
- L3 (Contract, prose placement) `docker/README.md:18`: the new paragraph "Each host port is 15400 plus the major version, …" sits between "from this same file:" and the table that colon introduces. Fix text: move that paragraph, unchanged, to directly below the table's last row (`| \`postgres15\` | 15 | 15415 | CI |`).

## Lenses

### Contract

Read the spec's outcome, three decisions, tests, scope and as-built lines against the diff and the live tree; the commit message's claims (the six files, the lint test holding the rule and the agreement) checked by grep and by running the test. The compose header and the README state the rule and its reason; the compose header's reason matches the spec. Port choice: 15415 to 15419 are not the default port of any common local service known to the reviewer (INFERRED); they sit clear of 5432, of the 15432 that some setups use for a second Postgres, and of RabbitMQ's 15672, and below 32768, so they also lie outside the macOS and Windows dynamic range of 49152 to 65535, which the old 54315 to 54320 fell inside. Ledger: every live place that names a port agrees with the rule; findings L2 and L3 are prose only. Not reached: whether GitHub's runners use the default range, which the spec also leaves unchecked.

### Scale

No storage code, statement, batch path or dialect profile is touched; nothing grows with input. Ledger: clean; nothing at scale to reach.

### Tests

Six mutants, each file backed up to the scratchpad and restored from the backup, both port tests run after each (EXECUTED). M1, postgres18 on 54318 in both files: new test red, old test green (only the new rule catches it). M2, postgres17 on 15427 in both files: new red, old green. M3, the workflow's postgres16 row on 15426: both red. M4a, a duplicate postgres row on 15420 after the original: both red. M4b, the same duplicate before the original: new green, old red (L1). M5, the workflow drops postgres16: both red. The red on the base files was reproduced. Ledger: the rule half is pinned only by the new test and is pinned well; the agreement half is pinned by the older test and partly by the new one. A compose service with no `ports` key raises `KeyError` rather than an assertion message (INFERRED from the unpacking), which still fails the test.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged, the file changed elsewhere: it gains the constants `DIALECT_WORKFLOW`, `TEST_COMPOSE`, `EPHEMERAL_PORT_FLOOR` and `TEST_PORT_BASE`, the `yaml` import, and one test.

Size: no module of `src/vfs` touched; allowlist unchanged.

Concerns and owners: the port rule belongs to the test databases' configuration and is held in `tests/lint`; the compose-to-workflow agreement was already owned by `tests/scripts/test_check_release_tag.py`, which tests the workflows, so the new test repeats that check (the duplication folded into L1). Moving the rule's two assertions into the older test would leave one owner; L1's fix text keeps the two tests and only makes the new one check each row, which is the smaller change. Ledger: no other misplacement.

### Adversarial

The attacks were the mutants above and the base-file red run, all EXECUTED; the compose file was rendered with every profile. The workflow and compose file agree on everything the job needs (READ, EXECUTED render): the five service names match the matrix's `service` values; `--wait --wait-timeout 300` waits on the compose healthcheck, which probes inside the container on 5432 and does not depend on the host port; `VFS_TEST_POSTGRES_URL` is built from `matrix.port`, which equals each service's published port; the readiness probe uses that URL. Ledger: no other failure found; the live run on a GitHub runner is not reached.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries touched: none; the change moves the host ports of disposable test containers and touches no SQL builder, path, permission, secret or MCP input. The test credentials `vfs:vfs` were already in these files and are unchanged. Blocks read: Obvious things. Records: one `rejected`, publishing on 0.0.0.0 exposes a test database on the host's network, rejected because the old ports were published the same way and the change only moves them.

## Standards checks

- Tests first: reproduced; the base `docker/compose.test.yml` and `.github/workflows/test-dialects.yml` were written over the tip copies, the new test failed with `postgres publishes 54320, inside the ephemeral range`, both files were restored from the scratchpad backups and `git status` was clean again.
- The constitution (`context/standards/constitution.md`): no article is touched; no primitive is composed or manipulated.
- The production posture (`AGENTS.md`): not touched; both engines' legs are unchanged apart from the address of the test server, and no scale cap is introduced.
- The patterns standard (`context/standards/how-we-code.md`): no named pattern applies to a configuration change; the new test asserts structure, never elapsed time.
- Tooling: `ruff check`, `ruff format --check` and `ty check` at zero on the changed test files (EXECUTED); the new import sits at the top; the two new comments are one line each; no spec, ADR or story number in comments or docstrings.

## Disposition

- L1: fixed as written. The test checks the set of services and then every matrix row's port, so a second row for one service is checked wherever it sits.
- L2: fixed as written. The README no longer says the host ports are offset from 5432.
- L3: fixed as written. The paragraph that gives the rule sits below the table.

## Verdict

Lands: no High or Medium stands; the ports follow the spec's one rule in every live place, the rule is pinned by a test that goes red on the old ports, and the three Lows are a test tightening and two README sentences.
