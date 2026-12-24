"""The shell on its vfs host shows the caller's rights: ``test -r``, ``test -w`` and ``ls -l``'s mode column
agree with what ``cat`` and ``>`` then do, as a named caller, on a list-only, a read-only, a writable and an
owned file, a directory with and without ``add``, and a read-only mount."""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from vfs.storage.grants import GrantLevel

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


async def _world() -> AsyncVirtualFileSystem:
    storage = InMemoryStorage()
    entries = [Entry(path=Path(f"/w/{name}"), content="x\n") for name in ("listed", "readable", "writable")]
    entries += [Entry(path=Path("/w/shut/kept"), content="x\n"), Entry(path=Path("/w/open/kept"), content="x\n")]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    grants: list[tuple[str, GrantLevel]] = [("/w", "list"), ("/w/readable", "read"), ("/w/writable", "contribute")]
    grants.append(("/w/shut", "read"))
    grants += [("/w/open", "add"), ("/w/mine", "add")]
    for path, level in grants:
        assert (await storage.grant(path=Path(path), principal="ada", level=level, authority=SYSTEM)).success
    assert (await storage.write(entries=[Entry(path=Path("/w/mine"), content="x\n")], authority=ADA)).success
    assert (await storage.revoke(path=Path("/w/mine"), principal="ada", authority=SYSTEM)).success
    fs = AsyncVirtualFileSystem(storage=storage)
    read_only = InMemoryStorage()
    assert (await read_only.write(entries=[Entry(path=Path("/f"), content="x\n")], authority=SYSTEM)).success
    await fs.add_mount(read_only, "/ro", permissions="read", authority=SYSTEM)
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    return fs


async def test_ls_long_prints_each_rows_mode_as_the_caller_is_shown_it() -> None:
    fs = await _world()
    listed = await fs.cli("ls -l /w", authority=ADA)
    assert listed.stdout == (
        "---------- file      listed\n"
        "-rw-rw-rw- file      mine\n"
        "drwxrwxrwx directory open\n"
        "-r--r--r-- file      readable\n"
        "dr-xr-xr-x directory shut\n"
        "-rw-rw-rw- file      writable\n"
    ), listed
    assert (await fs.cli("ls -l /ro", authority=ADA)).stdout == "-r--r--r-- file      f\n"


async def test_r_and_w_agree_with_what_cat_and_a_redirection_then_do() -> None:
    fs = await _world()
    for path in ("/w/listed", "/w/readable", "/w/writable", "/w/mine", "/ro/f"):
        asked = await fs.cli(f"test -r {path}; echo $?; [ -w {path} ]; echo $?", authority=ADA)
        readable, writable = (line == "0" for line in asked.stdout.split())
        assert (await fs.cli(f"cat {path} > /dev/null", authority=ADA)).exit_code == (0 if readable else 1), path
        wrote = await fs.cli(f"echo y > {path}", authority=ADA)
        assert (wrote.exit_code == 0) is writable, (path, wrote)
    for directory, writable in (("/w/open", True), ("/w/shut", False)):
        asked = await fs.cli(f"[[ -w {directory} ]]", authority=ADA)
        assert (asked.exit_code == 0) is writable, directory
        created = await fs.cli(f"echo y > {directory}/fresh", authority=ADA)
        assert (created.exit_code == 0) is writable, (directory, created)
