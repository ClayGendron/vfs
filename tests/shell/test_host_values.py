"""What the vfs host gives a line that is not a function of the line: the principal ``whoami`` prints,
and the waits ``sleep`` and ``timeout`` ask for, which the host waits on its event loop and ends at the
line's deadline. Nothing names the server's own user, host name or kernel. No test waits for real: the
host's ``sleep`` is replaced by one that only records what it was asked."""

from __future__ import annotations

import asyncio
import getpass
import platform

import pytest

from vfs import AsyncVirtualFileSystem, deadline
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


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """A fake clock the host's waits move and every deadline reads: a wait starts at the clock's
    reading and moves it to its own end, so waits that run together move it once."""
    now = [0.0]

    async def wait(seconds: float) -> None:
        start = now[0]
        await asyncio.sleep(0)
        now[0] = max(now[0], start + seconds)

    monkeypatch.setattr(deadline, "monotonic", lambda: now[0])
    monkeypatch.setattr(host_module, "sleep", wait)
    return now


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
    # An hour's deadline, so a slow start cannot spend it; the wait asked for is the time it has left.
    result = await run_line(AsyncVirtualFileSystem(), "sleep 100000; echo late", ADA, deadline=Deadline.after(3600))
    assert result.exit_code == host_module.DEADLINE_STATUS
    assert result.stdout == ""
    assert [error.kind for error in result.errors] == [ErrorKind.timeout]
    assert len(waits) == 1
    assert 0 < waits[0] <= 3600


async def test_timeout_bounds_the_wait_it_asks_for(waits: list[float]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), "timeout 3 sleep 10; echo $?", ADA)
    assert (result.stdout, result.exit_code) == ("124\n", 0)
    assert waits == [3.0]


async def test_the_waits_of_one_pipeline_run_together(clock: list[float]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), "sleep 2 | sleep 2", ADA)
    assert result.exit_code == 0
    assert clock == [2.0]


async def test_a_pipeline_of_waits_inside_the_deadline_ends_as_bash_ends(clock: list[float]) -> None:
    # Waits of 20 under a deadline of 30: in series they would pass it, together they end inside it.
    line = "sleep 20 | sleep 20; echo piped"
    result = await run_line(AsyncVirtualFileSystem(), line, ADA, deadline=Deadline.after(30))
    assert (result.stdout, result.exit_code, result.errors) == ("piped\n", 0, [])


async def test_timeout_spends_what_each_script_it_starts_took(clock: list[float]) -> None:
    # Each script waits 0.6 s: under `timeout 1` two leave nothing, so no third is started.
    fs = AsyncVirtualFileSystem()
    script = 'sleep 0.6\necho "ran $1"\n'
    assert (await fs.write(path="/w/s.sh", content=script, executable=True, parents=True, authority=ADA)).success
    line = "printf '1\\n2\\n3\\n4\\n' | timeout 1 xargs -n1 /w/s.sh"
    result = await run_line(fs, line, ADA, deadline=Deadline.after(3600))
    assert (result.stdout, result.exit_code) == ("ran 1\nran 2\n", 124)
    assert clock == [1.2]
