# The test databases listen outside the ephemeral port range

A draft, written on 2026-12-04 from one failed check on pull request 64. It is not reviewed, and nothing is built.

## The outcome wanted

A CI job that starts a test database never fails because its host port is already taken by an outgoing connection of the runner.

## The problem

Seen once, in GitHub Actions run 47263680743, job `conformance (postgres 18)`: `docker compose up` failed with "failed to bind host port for 0.0.0.0:54318:172.18.0.2:5432/tcp: address already in use", and no test ran. Nothing in the change under test touches the compose file.

`docker/compose.test.yml` publishes the test servers on host ports 54315 to 54320. Linux hands out local ports for outgoing connections from 32768 to 60999 by default (`/proc/sys/net/ipv4/ip_local_port_range`), so any process on the runner that opens a connection at the wrong moment can hold one of them. With five Postgres jobs on every push the chance per push is small and not zero.

## Decisions

1. **The published ports move below 32768.** Recommended: 15415 to 15420, keeping the last two digits as the Postgres version. Refused: retrying `docker compose up`, which hides the cause and still fails when the port is held for longer than the retry.
2. **Every place that names a port changes in the same commit:** `docker/compose.test.yml`, `.github/workflows/test-dialects.yml`, `docker/README.md`, `.claude/skills/db_test/SKILL.md` and `tests/storage/test_named_storages.py`.

## Tests

`tests/lint` gains a check that every host port published in `docker/compose.test.yml` is below 32768.

## Scope

In: the six ports and the five files that name them. Out: the containers' own port, 5432.

## Choices left for the owner

1. The new numbers. A local environment that has `VFS_TEST_POSTGRES_URL` set to port 54320 must change it, so the numbers are worth choosing once. Recommended: 15415 to 15420.

## Not checked

- Which process held the port; the runner's log does not say.
- Whether GitHub's runners use the default range.

## One line

The test ports sit where Linux allocates outgoing ports, so they move below 32768.
