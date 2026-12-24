"""Tests for the pieces every vfs command shares: the parser, principal names, exit codes, and opening the store."""

from __future__ import annotations

import io
import sqlite3
from collections import Counter
from contextlib import closing, nullcontext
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

    from sqlalchemy.ext.asyncio import AsyncEngine

    from vfs.base import AsyncVirtualFileSystem

WAL_SWITCH = SQLITE.file_settings[-1]
"""The file setting that takes a new file's write lock: the switch of its journal to a write-ahead log."""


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
    url: str, *, opened: bool, started: bool = False, beside_a_writer: bool = False, monkeypatch: pytest.MonkeyPatch
) -> tuple[list[str], list[str]]:
    """The statements a SQLite database sees for one ``ls``, and those of the tools' start awaited before it.

    The start's wait is unbounded here, so a slow machine cannot run the start beside the verb and reorder them.
    The kernel's own store is made first. It writes the mount's file through an engine of its own, and on a new
    file each switches the journal to WAL: where the two meet SQLite refuses one at once, and a mount refused
    sends its first touch again, two statements more. A switch already made takes no write lock, so once the
    store is made no writer can refuse the mount's. *beside_a_writer* holds the write lock through that switch.
    """
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 600_000)
    fs = kernel_from_url(url)
    storage = fs.mounts()[0].storage
    assert isinstance(storage, SQLiteStorage)
    engine = storage.engine
    await fs._kernel_store.ensure_ready()
    statements: list[str] = []
    held: list[int] = []
    event.listen(engine.sync_engine, "before_cursor_execute", lambda *a, **_kw: statements.append(a[2]))
    event.listen(engine.sync_engine, "checkout", lambda *_a: held.append(1))
    event.listen(engine.sync_engine, "checkin", lambda *_a: held.append(-1))
    with closing(_writer_through_the_switch(engine)) if beside_a_writer else nullcontext():
        return await _first_verb(fs, statements, held, opened=opened, started=started)


async def _first_verb(
    fs: AsyncVirtualFileSystem, statements: list[str], held: list[int], *, opened: bool, started: bool
) -> tuple[list[str], list[str]]:
    """Run the start-up check when *opened*, the tools' start when *started*, then one ``ls``; close *fs*."""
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
    """*statements* without the planner-statistics pass's."""
    return [statement for statement in statements if not is_statistics_statement(statement)]


def _writer_through_the_switch(engine: AsyncEngine) -> sqlite3.Connection:
    """A second connection that holds the file's write lock until the mount's switch to WAL has been answered.

    It stands for the kernel's own store, the other writer of a command's file. The statement the mount sends
    after its switch lets the lock go, so the order is forced by the statements and no clock is read.
    """
    writer = sqlite3.connect(str(engine.url.database), isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    sent: list[str] = []

    def let_go(_connection: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        if WAL_SWITCH in sent and writer.in_transaction:
            writer.execute("ROLLBACK")
        sent.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", let_go)
    return writer


async def _warmed(url: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """*url* after one command has made its schema and stored the tools' entries."""
    await _statements_of_a_first_verb(url, opened=True, monkeypatch=monkeypatch)
    return url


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


async def test_a_writer_beside_the_first_touch_adds_no_statement_to_a_command(
    tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A writer that holds the file while the mount sends its switch to WAL makes no first touch be sent again.

    In a command that writer is the kernel's own store, and whether it holds the file at that instant is the
    machine's scheduling, so the count of a command's statements may not depend on it, opened first or not.
    Where the store is not made first, the switch is refused here and each count holds the file settings twice.
    """
    urls = [f"sqlite+aiosqlite:///{tmp_path / f'{name}.db'}" for name in ("alone", "checked", "unchecked")]
    alone, _ = await _statements_of_a_first_verb(urls[0], opened=False, monkeypatch=monkeypatch)
    beside = [
        (await _statements_of_a_first_verb(url, opened=opened, beside_a_writer=True, monkeypatch=monkeypatch))[0]
        for url, opened in zip(urls[1:], (True, False), strict=True)
    ]
    assert [Counter(statements)[WAL_SWITCH] for statements in (alone, *beside)] == [1, 1, 1]
    assert [_own(statements) for statements in beside] == [_own(alone), _own(alone)]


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
    assert len(own_cold) == 21  # the last insert is the upsert of the tools' signatures, one call for them all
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
