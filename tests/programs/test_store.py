"""The programs a host put on this machine: the one object that finds them, when a file system asks which are
there, and what is said of a program whose files have gone."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
import wasiverse

from tests.support.base_doubles import RecorderStorage
from tests.support.programs import binary_in
from vfs import AsyncVirtualFileSystem, Authority, tool
from vfs.authority import Principal
from vfs.programs import PROGRAMS_LOGGER, store
from vfs.programs.store import (
    PROGRAM_WORDS,
    TRUST_COPIES_VARIABLE,
    downloaded_programs,
    files_gone,
    shared_wasiverse,
)
from vfs.result_errors import KIND_CONTRACTS, ErrorKind, RetryClass
from vfs.results.execution import exit_status

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path as HostPath

ADA = Authority.of(Principal("ada"))


@tool
def shout(text: str) -> str:
    """Shout a text back in capitals."""
    return text.upper()


class _Catalogued:
    """A stand-in for the one object: it counts its catalogue reads, and answers or raises as it is told."""

    def __init__(self, *downloaded: str, error: Exception | None = None) -> None:
        self.reads = 0
        self._downloaded = downloaded
        self._error = error

    def catalog(self) -> tuple[Any, ...]:
        self.reads += 1
        if self._error is not None:
            raise self._error
        names = dict.fromkeys(PROGRAM_WORDS.values())
        return tuple(SimpleNamespace(name=name, downloaded=name in self._downloaded) for name in names)


@pytest.fixture
def fresh_object() -> Iterator[None]:
    """No object kept from before the test, and none it made kept after it."""
    shared_wasiverse.cache_clear()
    yield
    shared_wasiverse.cache_clear()


def _standing_in(monkeypatch: pytest.MonkeyPatch, double: _Catalogued) -> _Catalogued:
    monkeypatch.setattr(store, "shared_wasiverse", lambda: double)
    return double


# ---------------------------------------------------------------------------
# The one object
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("fresh_object")
def test_one_wasiverse_is_made_at_the_first_call_and_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[object] = []

    def counted(**options: Any) -> object:
        made.append(options)
        return object()

    monkeypatch.setattr(store, "Wasiverse", counted)
    assert made == []
    first = shared_wasiverse()
    assert shared_wasiverse() is first
    assert made == [{"trust_copied_cache": False}]


@pytest.mark.usefixtures("fresh_object")
@pytest.mark.parametrize(
    ("value", "trusted", "logged"),
    [(None, False, 0), ("", False, 0), ("0", False, 0), ("1", True, 0), ("yes", False, 1)],
)
def test_copied_programs_are_trusted_only_where_the_host_says_1(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    value: str | None,
    trusted: bool,
    logged: int,
) -> None:
    """Guards a trust turned on by any value at all: a compiled program is machine code the process runs."""
    if value is None:
        monkeypatch.delenv(TRUST_COPIES_VARIABLE, raising=False)
    else:
        monkeypatch.setenv(TRUST_COPIES_VARIABLE, value)
    with caplog.at_level(logging.WARNING, PROGRAMS_LOGGER.name):
        held = shared_wasiverse()
        shared_wasiverse()
    assert f"trust_copied_cache={trusted}" in repr(held)
    assert "store=None, cache_dir=None" in repr(held)
    assert [record.levelno for record in caplog.records] == [logging.WARNING] * logged
    assert all("VFS_TRUST_COPIED_PROGRAMS" in line and "'yes'" in line for line in caplog.messages)


# ---------------------------------------------------------------------------
# What is downloaded
# ---------------------------------------------------------------------------


def test_the_words_are_the_pinned_releases() -> None:
    programs = shared_wasiverse().catalog()
    assert dict(PROGRAM_WORDS) == {word: held.name for held in programs for word in (held.name, *held.aliases)}
    assert (len(PROGRAM_WORDS), len(set(PROGRAM_WORDS.values()))) == (31, 9)


def test_an_empty_store_has_no_program(monkeypatch: pytest.MonkeyPatch, tmp_path: HostPath) -> None:
    monkeypatch.setenv("WASIVERSE_STORE", str(tmp_path))
    assert downloaded_programs() == frozenset()


def test_a_downloaded_program_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    double = _standing_in(monkeypatch, _Catalogued("jq", "python"))
    assert downloaded_programs() == frozenset({"jq", "python"})
    assert double.reads == 1


# ---------------------------------------------------------------------------
# When a file system asks
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("real_program_store")
async def test_making_a_file_system_reads_no_catalogue(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guards a server that makes its file system and then forks: a read as it is made would start the engine."""
    double = _standing_in(monkeypatch, _Catalogued("jq"))
    fs = AsyncVirtualFileSystem()
    assert (double.reads, fs._downloaded_programs) == (0, None)


@pytest.mark.usefixtures("real_program_store")
async def test_a_file_system_reads_the_catalogue_once_at_its_start(monkeypatch: pytest.MonkeyPatch) -> None:
    double = _standing_in(monkeypatch, _Catalogued("jq"))
    fs = AsyncVirtualFileSystem()
    assert (await fs.ls("/bin", authority=ADA)).success
    assert (double.reads, fs._downloaded_programs) == (1, frozenset({"jq"}))
    fs.add_tool(shout)
    assert (await fs.exec("/bin/shout", ["hi"], authority=ADA)).stdout == "HI"
    assert (await fs.cli("true", authority=ADA)).exit_code == 0
    assert (double.reads, fs._downloaded_programs) == (1, frozenset({"jq"}))


@pytest.mark.usefixtures("real_program_store")
async def test_a_root_that_keeps_no_tool_entries_reads_no_catalogue(monkeypatch: pytest.MonkeyPatch) -> None:
    double = _standing_in(monkeypatch, _Catalogued("jq"))
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    await fs.ls("/", authority=ADA)
    assert (double.reads, fs._downloaded_programs) == (0, None)


@pytest.mark.usefixtures("real_program_store")
@pytest.mark.parametrize(
    "error", [RuntimeError("the engine belongs to another process"), ImportError("no native module")], ids=repr
)
async def test_a_catalogue_that_raises_leaves_the_shells_words_served_and_logs_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    """Guards one missing library that takes every word of the shell away, or that leaves a verb as an exception."""
    double = _standing_in(monkeypatch, _Catalogued(error=error))
    fs = AsyncVirtualFileSystem()
    with caplog.at_level(logging.WARNING, PROGRAMS_LOGGER.name):
        assert (await fs.exec("/bin/true", authority=ADA)).exit_code == 0
        fs.add_tool(shout)
        assert (await fs.exec("/bin/shout", ["hi"], authority=ADA)).stdout == "HI"
        assert (await fs.cli("echo still here", authority=ADA)).stdout == "still here\n"
    assert (double.reads, fs._downloaded_programs) == (1, frozenset())
    assert [(record.name, record.levelno) for record in caplog.records] == [("vfs.programs", logging.WARNING)]
    assert f"{type(error).__name__}: {error}" in caplog.messages[0]


# ---------------------------------------------------------------------------
# A program whose files have gone
# ---------------------------------------------------------------------------


def test_files_gone_answers_126_and_never_retry_and_names_no_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: HostPath
) -> None:
    monkeypatch.setenv("WASIVERSE_STORE", str(tmp_path))
    error = files_gone("python3", wasiverse.NotDownloaded(f"{tmp_path}/python.wasm does not match its pin"))
    assert (error.kind, str(error.path)) == (ErrorKind.program_unavailable, "/bin/python3")
    assert error.message == (
        "Program unavailable: python3: the program python is not in this application's program store"
    )
    assert (exit_status(error.kind), error.retry_class, error.retryable) == (126, RetryClass.never, False)
    contract = KIND_CONTRACTS[ErrorKind.program_unavailable]
    assert contract.hint == (
        "The application's program store lacks this program's files, so a retry will fail until its host restores them."
    )
    assert contract.path_means == "the entry of the program whose files are missing"
    assert str(tmp_path) not in error.model_dump_json()


@pytest.mark.parametrize("changed", [False, True], ids=["an-absent-file", "a-changed-file"])
async def test_files_gone_logs_the_program_the_store_and_the_command(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: HostPath, changed: bool
) -> None:
    """The error is wasiverse's own, raised by a run over a store with no file and over one whose file is wrong."""
    named = "jq is not downloaded"
    if changed:
        binary = binary_in(tmp_path, "jq")
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"not the pinned bytes")
        named = "jq.wasm"
    monkeypatch.setenv("WASIVERSE_STORE", str(tmp_path))
    with pytest.raises(wasiverse.NotDownloaded) as raised:
        await shared_wasiverse().run_async("jaq", ["-n", "1"])
    with caplog.at_level(logging.WARNING, PROGRAMS_LOGGER.name):
        files_gone("jaq", raised.value)
    (line,) = caplog.messages
    assert caplog.records[0].name == "vfs.programs"
    assert line.startswith(f"jaq did not run: the files of the program jq are not right in the store {tmp_path}: ")
    assert named in line and "wasiverse download jq" in line


def test_files_gone_says_the_platforms_folder_where_no_store_is_named(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("WASIVERSE_STORE", raising=False)
    with caplog.at_level(logging.WARNING, PROGRAMS_LOGGER.name):
        files_gone("jq", wasiverse.NotDownloaded("jq is not downloaded"))
    assert "in the store the platform's folder: jq is not downloaded" in caplog.messages[0]
