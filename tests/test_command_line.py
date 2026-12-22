"""Tests for the pieces every vfs command shares: the parser, principal names, exit codes, and opening the store."""

from __future__ import annotations

import io
from collections import Counter
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event

from tests.support.statements import is_statistics_statement
from vfs import base as base_module
from vfs.authority import Authority, Principal
from vfs.command_line import EX_OK, CommandParser, exit_code, open_database, parse_principal_authority
from vfs.storage.backends import SQLiteStorage
from vfs.storage.backends.database.dialects import SQLITE
from vfs.url import kernel_from_url

if TYPE_CHECKING:
    from pathlib import Path as FsPath


@pytest.mark.parametrize("padded", [" anon ", "anon\n", "\tanon"])
def test_a_name_is_stripped_before_it_is_compared_with_the_anonymous_name(padded: str) -> None:
    """A padded anonymous name is the anonymous caller, as a padded system name is the system one."""
    assert parse_principal_authority(padded).actor.kind == "anonymous"
    with pytest.raises(ValueError, match="--actor requires a named non-anonymous"):
        parse_principal_authority(padded, actor="svc")
    with pytest.raises(ValueError, match="never run as system"):
        parse_principal_authority(padded.replace("anon", "system"))
    with pytest.raises(ValueError, match="invalid --as principal"):
        parse_principal_authority(" alice ")
    assert {subject.sub for subject in parse_principal_authority("alice smith").subjects} == {"alice smith"}


async def _statements_of_a_first_verb(
    url: str, *, opened: bool, started: bool = False, monkeypatch: pytest.MonkeyPatch
) -> tuple[list[str], list[str]]:
    """The statements a SQLite database sees for one ``ls``, and those of the tools' start awaited before it.

    The start's wait is unbounded here, so a slow machine cannot run the start beside the verb and reorder them.
    """
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 600_000)
    fs = kernel_from_url(url)
    storage = fs.mounts()[0].storage
    assert isinstance(storage, SQLiteStorage)
    engine = storage.engine
    statements: list[str] = []
    held: list[int] = []
    event.listen(engine.sync_engine, "before_cursor_execute", lambda *a, **_kw: statements.append(a[2]))
    event.listen(engine.sync_engine, "checkout", lambda *_a: held.append(1))
    event.listen(engine.sync_engine, "checkin", lambda *_a: held.append(-1))
    try:
        if opened:
            assert await open_database(fs) is None
            assert held and sum(held) == 0
        before_start = len(statements)
        if started:
            await fs._tools_ready()
        start = statements[before_start:]
        assert (await fs.cli("ls /", authority=Authority.of(Principal("alice")))).success
    finally:
        await fs.close()
    return statements, start


def _own(statements: list[str]) -> list[str]:
    """*statements* without the planner-statistics pass's, from where the first touch last began.

    The kernel's own records are kept through a second engine on the same file. On a new file both
    send the journal mode, one may be told the file is locked, and the storage then starts its
    first touch again: the try that finished is the one a command is compared by.
    """
    own = [statement for statement in statements if not is_statistics_statement(statement)]
    began = [at for at, statement in enumerate(own) if statement == SQLITE.file_settings[0]]
    return own[began[-1] :] if began else own


async def _warmed(url: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """*url* after one command has made its schema and stored the tools' entries."""
    await _statements_of_a_first_verb(url, opened=True, monkeypatch=monkeypatch)
    return url


def test_a_first_touch_that_began_again_is_compared_by_its_last_try() -> None:
    """Guards a command's count from a first touch the kernel's own records made start again on a new file."""
    first, second = SQLITE.file_settings
    assert _own([first, second, first, second, "PRAGMA encoding"]) == [first, second, "PRAGMA encoding"]
    assert _own([first, second, "PRAGMA encoding"]) == [first, second, "PRAGMA encoding"]
    assert _own(["BEGIN", "SELECT 1"]) == ["BEGIN", "SELECT 1"]


async def test_opening_the_database_adds_no_statement_to_a_command(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The start-up check is the first verb's own first touch, done earlier: the total of statements is unchanged."""
    for state in ("fresh", "warm"):
        urls = [f"sqlite+aiosqlite:///{tmp_path / f'{state}-{name}.db'}" for name in ("a", "b")]
        if state == "warm":
            urls = [await _warmed(url, monkeypatch) for url in urls]
        checked, _ = await _statements_of_a_first_verb(urls[0], opened=True, monkeypatch=monkeypatch)
        unchecked, _ = await _statements_of_a_first_verb(urls[1], opened=False, monkeypatch=monkeypatch)
        # The fresh start's write sets off the asynchronous planner-statistics pass, whose timing varies.
        assert _own(checked) == _own(unchecked), state


async def test_a_command_on_a_warm_database_pays_one_read_of_the_tools_entries(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every command is a new process and starts its tools: warm, that is one transaction of one read and no write."""
    url = await _warmed(f"sqlite+aiosqlite:///{tmp_path / 'a.db'}", monkeypatch)
    command, _ = await _statements_of_a_first_verb(url, opened=True, monkeypatch=monkeypatch)
    started, start = await _statements_of_a_first_verb(url, opened=True, started=True, monkeypatch=monkeypatch)
    own_start = _own(start)
    assert len(own_start) == 2
    assert own_start[0] == "BEGIN"
    assert own_start[1].startswith("SELECT vfs_entries.path, vfs_entries.kind, vfs_entries.content_hash")
    assert Counter(_own(command)) == Counter(_own(started))


async def test_a_command_on_a_fresh_database_writes_the_tools_entries_once(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first command writes every entry in its start; the next command's start writes none."""
    url = f"sqlite+aiosqlite:///{tmp_path / 'a.db'}"
    _, cold = await _statements_of_a_first_verb(url, opened=True, started=True, monkeypatch=monkeypatch)
    _, warm = await _statements_of_a_first_verb(url, opened=True, started=True, monkeypatch=monkeypatch)
    own_cold = _own(cold)
    own_warm = _own(warm)
    assert sum(statement.startswith("INSERT") for statement in own_cold) > 0
    assert len(own_cold) == 20
    assert not any(statement.startswith(("INSERT", "UPDATE", "DELETE")) for statement in own_warm)


async def test_opening_the_database_names_a_raised_driver_error_without_the_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A driver error that quotes the password is reported on one line with the password masked."""
    fs = kernel_from_url("postgresql+asyncpg://user:TOPSECRET_PW@127.0.0.1:1/db")
    root = fs.mounts()[0].storage

    async def _refuses() -> Any:
        msg = "bad option for user:TOPSECRET_PW\nsecond line"
        raise ValueError(msg)

    monkeypatch.setattr(root, "first_touch", _refuses)
    try:
        assert await open_database(fs) == "cannot open the database: bad option for user:*** second line"
    finally:
        await fs.close()


@pytest.mark.parametrize(("code", "expected"), [(None, EX_OK), ("fatal", 1)], ids=["none", "string"])
def test_exit_code_normalizes_system_exit(code: Any, expected: int) -> None:
    """``exit_code`` maps ``None`` to ``EX_OK`` and non-int exit payloads to 1."""
    assert exit_code(SystemExit(code)) == expected


def test_command_parser_ignores_empty_print_message() -> None:
    """``CommandParser._print_message`` is a no-op for empty strings."""
    out, err = io.StringIO(), io.StringIO()
    parser = CommandParser(stdout_stream=out, stderr_stream=err)
    parser._print_message("")
    assert out.getvalue() == "" and err.getvalue() == ""
