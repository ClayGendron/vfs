# The test databases listen outside the ephemeral port range

Built on 2026-12-04, from one failed check on pull request 64. The spec was not reviewed before it was built.

## The outcome wanted

A CI job that starts a test database never fails because its host port is already taken by an outgoing connection of the runner.

## The problem

Seen once, in GitHub Actions run 47263680743, job `conformance (postgres 18)`: `docker compose up` failed with "failed to bind host port for 0.0.0.0:54318:172.18.0.2:5432/tcp: address already in use", and no test ran. Nothing in the change under test touches the compose file.

`docker/compose.test.yml` publishes the test servers on host ports 54315 to 54320. Linux hands out local ports for outgoing connections from 32768 to 60999 by default (`/proc/sys/net/ipv4/ip_local_port_range`), so any process on the runner that opens a connection at the wrong moment can hold one of them. With five Postgres jobs on every push the chance per push is small and not zero.

## Decisions

1. **The published ports move below 32768.** Each host port is 15400 plus the Postgres major version, from 15 on 15415 to 19 on 15419. Refused: retrying `docker compose up`, which hides the cause and still fails when the port is held for longer than the retry.
2. **Every place that names a port changes in the same commit:** `docker/compose.test.yml`, `.github/workflows/test-dialects.yml`, `docker/README.md`, `.claude/skills/db_test/SKILL.md`, `context/standards/testing.md` and `tests/storage/test_named_storages.py`.
3. **The numbers are 15415 to 15419, one rule from version to port.** The draft recommended 15415 to 15420, which carried the old layout's one exception: Postgres 19 on 54320 rather than 54319. Without the exception a reader derives every port from the version alone, and the guard can state the rule. The range 15415 to 15419 holds no commonly used or well-known service port, sits clear of 5432, and lies below 32768 on every Linux default.

## Tests

`tests/lint` gains a check that every host port published in `docker/compose.test.yml` is below 32768 and is 15400 plus the major version its image names, and that the workflow's matrix names the same port for each service.

## Scope

In: the five ports and the six files that name them. Out: the containers' own port, 5432.

## As built

- `docker/compose.test.yml` publishes 15415 to 15419, and its header states the rule and its reason; `docker/README.md` carries the same rule above its table.
- `.github/workflows/test-dialects.yml`, `.claude/skills/db_test/SKILL.md`, `context/standards/testing.md` and `tests/storage/test_named_storages.py` name the new ports.
- `tests/lint/test_code_shape.py` gains `test_the_test_databases_listen_below_the_ephemeral_range_on_one_rule`, which failed on 54320 before the ports moved and passes after.
- `docker compose config` renders 15415 to 15419; Postgres 17, started under a separate compose project, answered `pg_isready` inside its container and a connection from the host on 15417.
- A local environment that has `VFS_TEST_POSTGRES_URL` set to port 54320 changes it to 15419, and a running container on 54320 is recreated from the new file.
- Dated records under `context/research/`, `context/reviews/`, `context/specifications/` and other work directories under `agents/` keep the old numbers as history.
- The workflow change is proven only by the pull request's own dialect run.

## Not checked

- Which process held the port; the runner's log does not say.
- Whether GitHub's runners use the default range.

## One line

The test ports sit where Linux allocates outgoing ports, so they move below 32768.
