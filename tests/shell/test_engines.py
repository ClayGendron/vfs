"""The shell's effects on the two engines vfs serves: each redirection and file program lands in
SQLite and in Postgres as it lands in memory, lines that append at once lose no line, and a finding
program's statements grow with the chunks of its list, never with each path."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.server_schemas import server_storage
from tests.support.statements import recorded
from vfs import AsyncVirtualFileSystem, Decision, ReadStep, SQLiteStorage, policy
from vfs.authority import Authority, Principal
from vfs.models.entry import Entry
from vfs.shell import host as host_module

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path

    from vfs.models import EntryRow
    from vfs.results import Rows
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
CONCURRENT_LINES = 20

LIST_STEP = 1_000
"""The paths each list of the statement-count test adds to the one before it."""

STATEMENTS_A_STEP = 10
"""The most statements one more ``LIST_STEP`` may cost: the storage fans 200 roots to a statement, on two legs."""


@asynccontextmanager
async def _stored(name: str, tmp_path: Path) -> AsyncGenerator[tuple[AsyncVirtualFileSystem, DatabaseStorage]]:
    if name == "sqlite":
        storage: DatabaseStorage = SQLiteStorage(path=tmp_path / "shell.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            yield fs, storage
        finally:
            await fs.close()
        return
    async with server_storage("VFS_TEST_POSTGRES_URL") as server:
        fs = AsyncVirtualFileSystem(storage=server)
        try:
            yield fs, server
        finally:
            await fs.close()


@asynccontextmanager
async def _engine(name: str, tmp_path: Path) -> AsyncGenerator[AsyncVirtualFileSystem]:
    async with _stored(name, tmp_path) as (fs, _):
        yield fs


ENGINES = [pytest.param("sqlite", id="sqlite"), pytest.param("postgres", marks=pytest.mark.postgres, id="postgres")]

ORDER_PAGE = 7
"""The listing page of the order test: small, so its names cross several pages on each engine."""

ORDER_NAMES = (
    "B", "Z", "a", "z", "0", "9", "-x", "_u", "a b", ".h", ".é", "..b", "é", "Ä", "ß", "ñ", "日本", "~t", "A-1",
    "a_2", "b.c", "C", "Z9", "y", "x0", "x-", ".z",
)  # fmt: skip
"""Names whose byte order differs from a case-folded, locale or code-point-unaware order."""


async def _body(fs: AsyncVirtualFileSystem, path: str) -> str:
    result = await fs.read(path, authority=SYSTEM)
    assert result.success, result.error_message
    return result.rows[0].content or ""


@pytest.mark.parametrize("engine", ENGINES)
async def test_chmod_lands_on_each_engine(engine: str, tmp_path: Path) -> None:
    async with _engine(engine, tmp_path) as fs:
        assert (await fs.mkdir("/w", authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        assert (await fs.grant("/w", "ada", "read_write", authority=SYSTEM)).success
        result = await fs.cli("cd /w; printf 'echo hi\\n' > s.sh; chmod +x s.sh; test -x s.sh && ls -F", authority=ADA)
        assert (result.stdout, result.stderr) == ("s.sh*\n", "")
        stat = (await fs.stat("/w/s.sh", authority=SYSTEM)).one()
        assert (stat.executable, stat.version) == (True, 2)


@pytest.mark.parametrize("engine", ENGINES)
async def test_each_effect_lands_on_the_engine(engine: str, tmp_path: Path) -> None:
    async with _engine(engine, tmp_path) as fs:
        assert (await fs.mkdir("/ro", authority=SYSTEM)).success
        assert (await fs.mkdir("/w", authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        assert (await fs.grant("/w", "ada", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/ro", "ada", "read", authority=SYSTEM)).success
        line = (
            "cd /w; echo one > t; echo two > t; echo a >> log; echo b >> log; set -C; echo x > fresh; "
            "echo y > fresh; set +C; touch empty; mkdir -p d/e; echo z > d/e/f; cp t d/copy; mv log d/moved; "
            "rm -r d/e; { echo kept; } > /ro/out; ls; ls d"
        )
        result = await fs.cli(line, authority=ADA)
        assert result.stdout == "d\nempty\nfresh\nt\ncopy\nmoved\n"
        assert "fresh: cannot overwrite existing file" in result.stderr
        assert "/ro/out" in result.stderr
        assert await _body(fs, "/w/t") == "two\n"
        assert await _body(fs, "/w/fresh") == "x\n"
        assert await _body(fs, "/w/empty") == ""
        assert await _body(fs, "/w/d/copy") == "two\n"
        assert await _body(fs, "/w/d/moved") == "a\nb\n"
        assert not (await fs.stat("/w/d/e", authority=SYSTEM)).success
        assert not (await fs.stat("/ro/out", authority=SYSTEM)).success


@pytest.mark.parametrize("engine", ENGINES)
async def test_noclobber_keeps_a_file_that_arrives_after_the_line_looked(
    engine: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a write that must create its file and is sent as one that may replace it.

    Under ``set -C`` the line looks for the file first, which refuses one already there and says nothing
    of one that arrives between the look and the write. A rival's file is written there, so the write alone
    can refuse, and its body must stand.
    """
    async with _engine(engine, tmp_path) as fs:
        assert (await fs.mkdir("/w", authority=SYSTEM)).success
        looked: list[str] = []
        real_stat = fs.stat

        async def stat_then_rival(path: str, **kwargs: Any) -> Rows[EntryRow]:
            result = await real_stat(path, **kwargs)
            if path == "/w/f" and not looked:
                looked.append(path)
                assert (await fs.write(path="/w/f", content="theirs\n", authority=SYSTEM)).success
            return result

        monkeypatch.setattr(fs, "stat", stat_then_rival)
        result = await fs.cli("set -C; echo mine > /w/f; echo st=$?", authority=ADA)
        assert looked == ["/w/f"]
        assert (result.stdout, result.stderr) == ("st=1\n", "bash: line 1: /w/f: File exists\n")
        assert await _body(fs, "/w/f") == "theirs\n"


@pytest.mark.parametrize("engine", ENGINES)
async def test_lines_that_append_at_once_lose_no_line(engine: str, tmp_path: Path) -> None:
    async with _engine(engine, tmp_path) as fs:
        lines = [fs.cli(f"echo line{n} >> /log", authority=ADA) for n in range(CONCURRENT_LINES)]
        results = await asyncio.gather(*lines)
        assert {r.exit_code for r in results} == {0}
        written = (await _body(fs, "/log")).splitlines()
        assert sorted(written) == sorted(f"line{n}" for n in range(CONCURRENT_LINES))


@pytest.mark.slow
@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize(
    ("program", "printed"),
    [
        ("search refund", [10, 10, 10]),
        ("grep -l refund", [LIST_STEP // 2, LIST_STEP, 3 * LIST_STEP // 2]),
        ("grep -c refund", [LIST_STEP, 2 * LIST_STEP, 3 * LIST_STEP]),
        ("glob 'f*'", [LIST_STEP, 2 * LIST_STEP, 3 * LIST_STEP]),
        ("traverse -n 5 outbound", [5, 5, 5]),
    ],
)
async def test_a_statement_count_grows_with_the_chunks_of_the_list(
    engine: str, tmp_path: Path, program: str, printed: list[int]
) -> None:
    """Three lists, each ``LIST_STEP`` paths longer: each step costs the same few statements, never one a path."""
    async with _stored(engine, tmp_path) as (fs, storage):
        files = [
            Entry(path=f"/many/f{at}", content="refund policy\n" if at % 2 else "none here\n")
            for at in range(3 * LIST_STEP)
        ]
        assert (await fs.write(files, parents=True, authority=SYSTEM)).success
        for steps in (1, 2, 3):
            listed = "".join(f"/many/f{at}\n" for at in range(steps * LIST_STEP))
            assert (await fs.write(path=f"/lists/{steps}", content=listed, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/", "ada", "read", authority=SYSTEM)).success
        # The caller's first line loads its grants; that load is no part of a list's cost.
        assert (await fs.cli("glob f0 /many", authority=ADA)).stdout == "/many/f0\n"
        statements = recorded(storage)
        counts: list[int] = []
        for steps, lines in zip((1, 2, 3), printed, strict=True):
            statements.clear()
            result = await fs.cli(f"{program} --files-from=/lists/{steps} | wc -l", authority=ADA)
            assert (result.stdout.strip(), result.stderr) == (str(lines), "")
            counts.append(len(statements))
        first, second, third = counts
        assert second - first == third - second
        assert 0 <= second - first <= STATEMENTS_A_STEP


@pytest.mark.parametrize("engine", ENGINES)
async def test_a_listing_pages_in_the_order_ls_prints(
    engine: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pages cross the engine's order: ``ls -a`` prints byte order across them, and a reader that stops asks one."""
    monkeypatch.setattr(host_module, "LISTING_PAGE", ORDER_PAGE)
    async with _engine(engine, tmp_path) as fs:
        files = [Entry(path=f"/d/{name}", content="x\n") for name in ORDER_NAMES]
        assert (await fs.write(files, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/", "ada", "read", authority=SYSTEM)).success
        calls: list[Rows[EntryRow]] = []
        real_ls = fs.ls

        async def spy(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
            result = await real_ls(*args, **kwargs)
            calls.append(result)
            return result

        monkeypatch.setattr(fs, "ls", spy)
        result = await fs.cli("ls -a /d", authority=ADA)
        want = sorted([*ORDER_NAMES, ".", ".."], key=lambda name: name.encode())
        assert (result.stdout, result.stderr) == ("".join(f"{name}\n" for name in want), "")
        assert len(calls) == -(-len(ORDER_NAMES) // ORDER_PAGE)
        calls.clear()
        result = await fs.cli("ls /d | head -3", authority=ADA)
        assert result.stdout == "".join(f"{name}\n" for name in [n for n in want if not n.startswith(".")][:3])
        assert len(calls) == 1


@pytest.mark.parametrize("engine", ENGINES)
async def test_install_and_lookup_obey_the_callers_rights(engine: str, tmp_path: Path) -> None:
    """Write refused below add, script blocked until chmod +x by owner, and revoke mid-line takes effect immediately."""
    async with _engine(engine, tmp_path) as fs:
        assert (await fs.mkdir("/ro", authority=SYSTEM)).success
        assert (await fs.mkdir("/w", authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        assert (await fs.grant("/ro", "ada", "read", authority=SYSTEM)).success
        assert (await fs.grant("/w", "ada", "add", authority=SYSTEM)).success

        # Write refused below add.
        r_ro = await fs.cli("printf 'echo hi\\n' > /ro/s.sh", authority=ADA)
        assert r_ro.exit_code != 0

        # Owner creates script in /w (at add), cannot run without bit (126), sets bit as owner, then runs it.
        r_install = await fs.cli("printf 'echo ran-ok\\n' > /w/s.sh; PATH=/w s.sh", authority=ADA)
        assert r_install.exit_code == 126
        assert "Permission denied" in r_install.stderr

        r_run = await fs.cli("chmod +x /w/s.sh && PATH=/w s.sh", authority=ADA)
        assert (r_run.success, r_run.exit_code, r_run.stdout) == (True, 0, "ran-ok\n")

        # Revoke between two commands of one line: first ping succeeds, revokes bob's grant, second ping fails 127.
        bob = Authority.of(Principal("bob"))
        assert (await fs.mkdir("/shared", authority=SYSTEM)).success
        assert (await fs.write(path="/shared/marker", content="go\n", authority=SYSTEM)).success
        assert (await fs.write(path="/shared/after", content="", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/shared/ping",
                content="#!/bin/bash\ncat /shared/marker\ncat /shared/after 2>/dev/null || true\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (await fs.grant("/shared", "bob", "read", authority=SYSTEM)).success

        revoked = False

        @policy
        async def revoke_during_first(step: ReadStep) -> Decision:
            nonlocal revoked
            if not revoked and any(str(p) == "/shared/after" for p in (step.paths or (step.path,))):
                revoked = True
                assert (await fs.revoke("/shared", "bob", authority=SYSTEM)).success
            return Decision.allow()

        fs.add_policy(revoke_during_first)
        r_two = await fs.cli("PATH=/shared; ping; echo first=$?; ping; echo second=$?", authority=bob)
        assert revoked is True
        assert r_two.stdout == "go\nfirst=0\nsecond=127\n"
        assert "command not found" in r_two.stderr
