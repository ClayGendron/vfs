"""``-nt`` and ``-ot`` in a line compare the ``updated_at`` each ``stat`` returns as the caller, so a file
written later is newer, and one that exists is newer than one that does not."""

from __future__ import annotations

from datetime import UTC, datetime

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.shell import host as host_module

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


async def _two_files() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/old", content="o", authority=SYSTEM)).success
    assert (await fs.write(path="/new", content="n", authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read", authority=SYSTEM)).success
    return fs


async def test_a_file_written_later_is_newer() -> None:
    fs = await _two_files()
    old = (await fs.stat("/old", authority=SYSTEM)).rows[0].updated_at
    new = (await fs.stat("/new", authority=SYSTEM)).rows[0].updated_at
    assert old is not None and new is not None and old < new
    line = (
        "[ /new -nt /old ]; echo $?; [ /old -nt /new ]; echo $?; [[ /old -ot /new ]]; echo $?; "
        "[ /new -ot /old ]; echo $?; [ /new -nt /gone ]; echo $?; [ /gone -ot /new ]; echo $?; "
        "[ /old -nt /old ]; echo $?"
    )
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == "0\n1\n0\n1\n0\n0\n1\n"


async def test_a_stat_answers_with_its_time_in_microseconds() -> None:
    fs = await _two_files()
    row = (await fs.stat("/old", authority=SYSTEM)).rows[0]
    assert row.updated_at is not None
    stamp = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=UTC)
    host = host_module._Host(fs, ADA, 10)
    answered, reply = await host.answer("stat", {"path": "/old"})
    assert answered == "stat"
    assert isinstance(reply, tuple)
    kind, size, executable, modified, can_read, can_write = reply
    assert (kind, size, executable, can_read, can_write) == ("file", 1, False, True, True)
    assert isinstance(modified, int)
    assert datetime.fromtimestamp(0, UTC) + host_module.MICROSECOND * modified == stamp


def test_a_time_without_a_zone_reads_as_utc() -> None:
    naive = datetime(2026, 12, 9, 12, 0, 0, 7, tzinfo=UTC).replace(tzinfo=None)
    assert host_module._micros(naive) == host_module._micros(naive.replace(tzinfo=UTC))
    assert host_module._micros(None) is None
