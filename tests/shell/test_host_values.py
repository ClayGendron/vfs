"""What the vfs host gives a line that is not a function of the line: the principal ``whoami`` prints,
and the waits ``sleep`` and ``timeout`` ask for, which the host waits on its event loop and ends at the
line's deadline. Nothing names the server's own user, host name or kernel. No test waits for real: the
host's ``sleep`` is replaced by one that only records what it was asked."""

from __future__ import annotations

import getpass
import platform

import pytest

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline
from vfs.results import ErrorKind
from vfs.shell import host as host_module
from vfs.shell import run_line

ADA = Authority.of(Principal("ada"))


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The seconds each wait of the host asked for, in order; none waits."""
    asked: list[float] = []

    async def record(seconds: float) -> None:
        asked.append(seconds)

    monkeypatch.setattr(host_module, "sleep", record)
    return asked


async def test_whoami_prints_the_principal_the_line_runs_as() -> None:
    result = await run_line(AsyncVirtualFileSystem(), "whoami", ADA)
    assert (result.stdout, result.exit_code) == ("ada\n", 0)


async def test_no_value_names_the_server() -> None:
    result = await run_line(AsyncVirtualFileSystem(), "hostname; uname -a", ADA)
    assert result.exit_code == 0
    assert result.stdout.splitlines()[0] == host_module.HOST_NAME
    assert result.stdout.split()[1] == "vfs"
    for leaked in (platform.node(), platform.system(), platform.release(), getpass.getuser()):
        assert leaked not in result.stdout.split()


async def test_sleep_waits_on_the_host_and_is_no_verb_call(waits: list[float]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), "sleep 2; sleep 0.5; echo done", ADA, limits={"verb_calls": 0})
    assert (result.stdout, result.exit_code) == ("done\n", 0)
    assert waits == [2.0, 0.5]


async def test_a_wait_past_the_deadline_ends_the_line_at_the_deadline(waits: list[float]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), "sleep 1000; echo late", ADA, deadline=Deadline.after(5))
    assert result.exit_code == host_module.DEADLINE_STATUS
    assert result.stdout == ""
    assert [error.kind for error in result.errors] == [ErrorKind.timeout]
    assert len(waits) == 1
    assert 0 < waits[0] <= 5


async def test_timeout_bounds_the_wait_it_asks_for(waits: list[float]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), "timeout 3 sleep 10; echo $?", ADA)
    assert (result.stdout, result.exit_code) == ("124\n", 0)
    assert waits == [3.0]
