"""The address by which a CI job reaches its Postgres server: the container's own, or a failure in words."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "postgres_url.sh"
WORKFLOW = REPO / ".github" / "workflows" / "test-dialects.yml"

# Answers `compose ... ps -q <service>` with an id, and `inspect ... <id>` with the addresses.
DOCKER = """#!/bin/sh
case "$1" in
  compose) for word; do service=$word; done; [ "$service" = postgres16 ] && printf '%s' "$CONTAINER" ;;
  inspect) for word; do id=$word; done; [ "$id" = "$CONTAINER" ] && printf '%s' "$ADDRESSES" ;;
esac
exit 0
"""


@pytest.mark.parametrize("driver", ["asyncpg", "psycopg"])
def test_the_url_names_the_containers_own_address(tmp_path: Path, driver: str) -> None:
    found = _url(tmp_path, "postgres16", driver, container="abc123", addresses="172.18.0.7\n")
    assert (found.returncode, found.stdout) == (0, f"postgresql+{driver}://vfs:vfs@172.18.0.7:5432/vfs\n")


@pytest.mark.parametrize(
    ("container", "addresses", "said"),
    [
        ("", "", "the service postgres16 runs no container"),
        ("abc123", "", "one IPv4 address"),
        ("abc123", "\n", "one IPv4 address"),
        ("abc123", "172.18.0.7\n172.19.0.7\n", "one IPv4 address"),
        ("abc123", "invalid IP\n", "one IPv4 address"),
    ],
    ids=["no-container", "no-network", "no-address", "two-addresses", "not-an-address"],
)
def test_an_address_that_cannot_be_found_is_a_failure_and_no_url(
    tmp_path: Path, container: str, addresses: str, said: str
) -> None:
    """Guards a fall back to the published port, which passes every test and is slower for good, unseen."""
    found = _url(tmp_path, "postgres16", "asyncpg", container=container, addresses=addresses)
    assert (found.returncode, found.stdout) == (1, "")
    assert said in found.stderr


def test_the_dialect_workflow_takes_its_url_from_the_script_alone() -> None:
    """Guards the published port coming back, and a job whose URL is set where the script's failure is not seen."""
    text = WORKFLOW.read_text()
    assert "localhost" not in text and "127.0.0.1" not in text
    job = yaml.safe_load(text)["jobs"]["conformance"]
    assert not [name for name in job["env"] if name.startswith("VFS_TEST_POSTGRES")]
    runs = [str(step.get("run")) for step in job["steps"]]
    (at,) = [n for n, run in enumerate(runs) if "scripts/postgres_url.sh" in run]
    # An assignment keeps the script's exit status; the same call inside `echo` would drop it.
    assert runs[at].startswith("url=$(scripts/postgres_url.sh ${{ matrix.service }} ")
    assert "GITHUB_ENV" in runs[at]
    (started,) = [n for n, run in enumerate(runs) if "docker compose" in run]
    (probed,) = [n for n, run in enumerate(runs) if "VFS_TEST_POSTGRES_URL:-" in run]
    assert started < at < probed


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _url(
    tmp_path: Path, service: str, driver: str, *, container: str, addresses: str
) -> subprocess.CompletedProcess[str]:
    """The script run against a ``docker`` that knows one container and answers as told."""
    docker = tmp_path / "docker"
    docker.write_text(DOCKER)
    docker.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "CONTAINER": container,
        "ADDRESSES": addresses,
    }
    return subprocess.run([SCRIPT, service, driver], env=env, capture_output=True, text=True, timeout=60, check=False)
