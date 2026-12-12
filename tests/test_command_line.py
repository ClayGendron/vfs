"""Tests for the pieces every vfs command shares: the parser, principal names, exit codes, and opening the store."""

from __future__ import annotations

import io
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.command_line import EX_OK, CommandParser, exit_code, open_database, parse_principal_authority
from vfs.storage.backends import SQLiteStorage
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


async def _statements_of_a_first_verb(url: str, *, opened: bool) -> list[str]:
    """The statements a fresh SQLite database sees for one ``ls``, with or without the start-up check before it."""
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
        assert (await fs.cli("ls /", authority=Authority.of(Principal("alice")))).success
    finally:
        await fs.close()
    return statements


async def test_opening_the_database_adds_no_statement_to_a_command(tmp_path: FsPath) -> None:
    """The start-up check is the first verb's own first touch, done earlier: the total of statements is unchanged."""
    checked = await _statements_of_a_first_verb(f"sqlite+aiosqlite:///{tmp_path / 'a.db'}", opened=True)
    unchecked = await _statements_of_a_first_verb(f"sqlite+aiosqlite:///{tmp_path / 'b.db'}", opened=False)
    assert checked == unchecked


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
