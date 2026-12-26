"""Tests for the ``vfs`` command: ``sh``, ``rebuild``, and what every command shares as it starts."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any

import pytest
from wasiverse import NotDownloaded, SnapshotFailed

import vfs.command_line
from tests.support import command_line as command_line_support
from tests.support.programs import ImageDouble, ProgramDouble, raising
from vfs.base import AsyncVirtualFileSystem
from vfs.cli import _run, _write_run_output, main
from vfs.command_line import EX_CONFIG, EX_OK, EX_USAGE
from vfs.models import EntryRow
from vfs.programs import image as image_module
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Maintenance, RenderingReport, Rows, Run
from vfs.storage.backends import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Callable


class _TtyStringIO(io.StringIO):
    """Stream stub reporting ``isatty() == True`` for interactive REPL tests."""

    def isatty(self) -> bool:
        return True


class _NoRebuildStorage:
    """Minimal read-only backend omitting ``SupportsRebuild``."""

    name = "norebuild"
    description = "stub"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(self, **_kw: Any) -> Rows[EntryRow]:
        return Rows[EntryRow]()

    async def stat(self, **_kw: Any) -> Rows[EntryRow]:
        return Rows[EntryRow]()

    async def ls(self, **_kw: Any) -> Rows[EntryRow]:
        return Rows[EntryRow]()

    async def tree(self, **_kw: Any) -> Rows[EntryRow]:
        return Rows[EntryRow]()


class _KbReadline(io.StringIO):
    """Non-TTY input stream raising ``KeyboardInterrupt`` on ``readline()``."""

    def readline(self, size: int = -1) -> str:
        raise KeyboardInterrupt


@pytest.fixture(autouse=True)
def clear_vfs_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure ambient ``VFS_*`` environment variables never leak across CLI tests."""
    command_line_support.clear_vfs_env(monkeypatch)


@pytest.fixture
def sqlite_db_path(tmp_path: FsPath) -> FsPath:
    """Path for an isolated per-test SQLite database file."""
    return tmp_path / "cli.db"


@pytest.fixture
def sqlite_url(sqlite_db_path: FsPath) -> str:
    """Async SQLite URL pointing at ``sqlite_db_path``."""
    return f"sqlite+aiosqlite:///{sqlite_db_path}"


@pytest.fixture
def seeded_sh_url(tmp_path: FsPath) -> str:
    """SQLite database pre-populated with ``/notes/hello.md`` for ``sh`` and ``rebuild`` tests."""
    db_file = tmp_path / "sh.db"

    async def _seed() -> None:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(db_file), posture="read_write"))
        try:
            assert (await fs.write(path="/notes/hello.md", content="hello from vfs\n", parents=True)).success is True
        finally:
            await fs.close()

    asyncio.run(_seed())
    return f"sqlite+aiosqlite:///{db_file}"


@pytest.fixture
def rebuilt_sh_url(seeded_sh_url: str) -> str:
    """Seeded SQLite database with an initial index published for ``--refresh`` tests."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", seeded_sh_url, "--embedder", "hash:64"], stdout=out, stderr=err) == EX_OK
    return seeded_sh_url


@pytest.fixture
def tracked_closes(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Record ``True`` each time a router a command opened is closed."""
    return command_line_support.track_closes(monkeypatch)


def _mock_rebuild_router(
    monkeypatch: pytest.MonkeyPatch,
    db_url: str,
    report: Maintenance,
) -> Callable[..., AsyncVirtualFileSystem]:
    real_router = vfs.command_line.kernel_from_url

    def _factory(*_a: Any, **_kw: Any) -> AsyncVirtualFileSystem:
        fs = real_router(db_url)
        root = fs.mounts()[0].storage

        async def _fake_rebuild(*_ra: Any, **_rkw: Any) -> Maintenance:
            return report

        monkeypatch.setattr(root, "rebuild", _fake_rebuild)
        return fs

    return _factory


def _patch_flaky_cli_router(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch ``kernel_from_url`` so the first ``fs.cli`` call raises ``KeyboardInterrupt``."""
    real_router = vfs.command_line.kernel_from_url

    def _kb_router(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        fs = real_router(*args, **kwargs)
        orig_cli = fs.cli
        calls = {"n": 0}

        async def _flaky_cli(line: str, **kw: Any) -> Any:
            calls["n"] += 1
            if calls["n"] == 1:
                raise KeyboardInterrupt
            return await orig_cli(line, **kw)

        monkeypatch.setattr(fs, "cli", _flaky_cli)
        return fs

    monkeypatch.setattr(vfs.command_line, "kernel_from_url", _kb_router)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def test_cli_version_prints_package_version() -> None:
    """``vfs --version`` prints the ``vfs <version>`` banner via both ``_run`` and ``main``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["--version"], stdout=out, stderr=err) == EX_OK
    assert out.getvalue().startswith("vfs ")
    assert main(["--version"]) == EX_OK


# ---------------------------------------------------------------------------
# vfs sh: one-shot, REPL, TTY, and error paths
# ---------------------------------------------------------------------------


def test_sh_dash_c_runs_single_command(seeded_sh_url: str) -> None:
    """``vfs sh -c`` executes one command under ``--cwd`` and ``--as``."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        ["sh", "--url", seeded_sh_url, "--cwd", "/notes", "--as", "alice", "-c", "cat hello.md"],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_OK and out.getvalue() == "hello from vfs\n" and err.getvalue() == ""


def test_sh_positional_line_runs_single_command(seeded_sh_url: str) -> None:
    """``vfs sh <line>`` executes a positional command line under ``--cwd``."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", seeded_sh_url, "--cwd", "/notes", "cat hello.md"], stdout=out, stderr=err)
    assert rc == EX_OK and out.getvalue() == "hello from vfs\n"


_SH_USAGE_CASES: dict[str, Callable[[str], list[str]]] = {
    "missing-url": lambda _u: ["sh"],
    "both-dash-c-and-positional": lambda u: ["sh", "--url", u, "-c", "ls", "ls"],
    "as-system": lambda u: ["sh", "--url", u, "--as", "system", "-c", "ls"],
    "nul-in-cwd": lambda u: ["sh", "--url", u, "--cwd", "/\x00bad", "-c", "ls"],
}


@pytest.mark.parametrize("build_argv", _SH_USAGE_CASES.values(), ids=_SH_USAGE_CASES.keys())
def test_sh_usage_errors_exit_usage(build_argv: Callable[[str], list[str]], seeded_sh_url: str) -> None:
    """Invalid ``vfs sh`` CLI invocations exit ``EX_USAGE``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(build_argv(seeded_sh_url), stdout=out, stderr=err) == EX_USAGE


def test_sh_sync_driver_exits_config() -> None:
    """``vfs sh`` refuses sync SQLite URLs with ``EX_CONFIG``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", "sqlite:///sync.db", "-c", "ls"], stdout=out, stderr=err) == EX_CONFIG


@pytest.mark.parametrize(
    "command",
    ["echo 'unterminated", "cat /does_not_exist"],
    ids=["syntax-error", "missing-file"],
)
def test_sh_failed_command_writes_stderr(command: str, seeded_sh_url: str) -> None:
    """Shell syntax errors and failing commands write diagnostics to stderr and exit non-zero."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", seeded_sh_url, "-c", command], stdout=out, stderr=err)
    assert rc != 0 and err.getvalue() != ""


def test_sh_piped_repl_omits_prompts_stopping_on_exit(seeded_sh_url: str) -> None:
    """Piped multi-line REPL emits zero prompts on non-TTY stdin and stops on ``exit``."""
    piped_in = io.StringIO("\nls /notes\ncat /notes/hello.md\nexit\necho unreachable\n")
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", seeded_sh_url], stdin=piped_in, stdout=out, stderr=err)
    assert rc == EX_OK
    assert "hello.md" in out.getvalue() and "hello from vfs\n" in out.getvalue()
    assert "unreachable" not in out.getvalue()
    assert "vfs:/" not in err.getvalue()


def test_sh_empty_piped_repl_exits_ok(seeded_sh_url: str) -> None:
    """An empty EOF piped REPL returns ``EX_OK``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", seeded_sh_url], stdin=io.StringIO(""), stdout=out, stderr=err) == EX_OK


def test_sh_interactive_tty_repl_prompts_surviving_readline_interrupt(seeded_sh_url: str) -> None:
    """Interactive TTY REPL emits prompts, skips blank lines, and survives ``KeyboardInterrupt`` on readline."""
    tty_err = _TtyStringIO()
    tty_out = io.StringIO()
    lines_iter = iter(["\n", "echo tty-ok\n", "quit\n"])
    kb_once = {"readline": True}

    class _InteractiveIn(_TtyStringIO):
        def readline(self, size: int = -1) -> str:
            if kb_once["readline"]:
                kb_once["readline"] = False
                raise KeyboardInterrupt
            return next(lines_iter, "")

    rc = _run(["sh", "--url", seeded_sh_url], stdin=_InteractiveIn(), stdout=tty_out, stderr=tty_err)
    assert rc == EX_OK
    assert "vfs:/> " in tty_err.getvalue()
    assert "tty-ok\n" in tty_out.getvalue()


def test_sh_interactive_tty_repl_survives_command_interrupt(
    seeded_sh_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Interactive ``KeyboardInterrupt`` during ``fs.cli`` continues cleanly to the next line."""
    _patch_flaky_cli_router(monkeypatch)
    tty_err, tty_out = _TtyStringIO(), io.StringIO()
    rc = _run(
        ["sh", "--url", seeded_sh_url],
        stdin=_TtyStringIO("echo first\necho second\n"),
        stdout=tty_out,
        stderr=tty_err,
    )
    assert rc == EX_OK and "second\n" in tty_out.getvalue()


def test_sh_non_interactive_command_interrupt_exits_ok(
    seeded_sh_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-interactive ``KeyboardInterrupt`` during ``fs.cli`` exits ``EX_OK``."""
    _patch_flaky_cli_router(monkeypatch)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", seeded_sh_url], stdin=io.StringIO("echo boom\n"), stdout=out, stderr=err) == EX_OK


def test_sh_non_interactive_readline_interrupt_exits_ok(seeded_sh_url: str) -> None:
    """Non-interactive ``KeyboardInterrupt`` during ``readline`` exits ``EX_OK``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", seeded_sh_url], stdin=_KbReadline(), stdout=out, stderr=err) == EX_OK


# ---------------------------------------------------------------------------
# vfs rebuild
# ---------------------------------------------------------------------------


def test_rebuild_full_reports_embedded_model(seeded_sh_url: str) -> None:
    """``vfs rebuild`` rebuilds the index and prints embedded counts and model id."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["rebuild", "--url", seeded_sh_url, "--embedder", "hash:64"], stdout=out, stderr=err)
    assert rc == EX_OK, err.getvalue()
    assert "rebuilt" in out.getvalue()
    assert "embedded=" in out.getvalue()
    assert "model=hash/blake2b-tokens-bigrams@64" in out.getvalue()


def test_rebuild_refresh_reports_refreshed(rebuilt_sh_url: str) -> None:
    """``vfs rebuild --refresh`` performs an incremental refresh and prints ``refreshed``."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["rebuild", "--url", rebuilt_sh_url, "--embedder", "hash:64", "--refresh"], stdout=out, stderr=err)
    assert rc == EX_OK, err.getvalue()
    assert "refreshed" in out.getvalue()


def test_rebuild_missing_url_exits_usage() -> None:
    """``vfs rebuild`` without ``--url`` or ``VFS_URL`` exits ``EX_USAGE``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild"], stdout=out, stderr=err) == EX_USAGE


def test_rebuild_sync_driver_exits_config() -> None:
    """``vfs rebuild`` refuses sync SQLite URLs with ``EX_CONFIG``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", "sqlite:///sync.db"], stdout=out, stderr=err) == EX_CONFIG


@pytest.mark.parametrize("command", [["sh", "-c", "ls"], ["rebuild"], ["serve", "--as", "alice"]])
def test_a_url_the_engine_refuses_exits_config(command: list[str]) -> None:
    """A SQLite URL with a user and password exits ``EX_CONFIG`` with no traceback and no password."""
    out, err = io.StringIO(), io.StringIO()
    url = "sqlite+aiosqlite://user:TOPSECRET_PW@/tmp/x.db"
    argv = [command[0], "--url", url, *command[1:]]
    assert _run(argv, stdout=out, stderr=err) == EX_CONFIG
    assert "invalid database URL" in err.getvalue()
    assert "TOPSECRET_PW" not in err.getvalue()


_DOWN = "user:TOPSECRET_PW@127.0.0.1:1/db"
_REFUSED_AT_FIRST_CONNECT: dict[str, str] = {
    "postgres-down": f"postgresql+asyncpg://{_DOWN}",
    "asyncpg-unknown-option": f"postgresql+asyncpg://{_DOWN}?bogus_option=1",
    "asyncpg-bad-ssl": f"postgresql+asyncpg://{_DOWN}?ssl=bogus",
    "asyncpg-bad-timeout": f"postgresql+asyncpg://{_DOWN}?command_timeout=abc",
    "asyncpg-bad-cache-size": f"postgresql+asyncpg://{_DOWN}?statement_cache_size=x",
    "psycopg-unknown-option": f"postgresql+psycopg://{_DOWN}?bogus_option=1",
    "sqlite-not-a-database": "sqlite+aiosqlite:///{tmp}/not-a-database.db",
}


# One function opens the database for all three commands, so ``sh`` meets every refusal and the others one.
@pytest.mark.parametrize(
    ("command", "url_id"),
    [
        *((["sh", "-c", "ls /"], url_id) for url_id in sorted(_REFUSED_AT_FIRST_CONNECT)),
        (["rebuild"], "sqlite-not-a-database"),
        (["serve", "--transport", "stdio", "--as", "alice"], "sqlite-not-a-database"),
    ],
)
def test_a_database_refused_at_first_connect_exits_config_in_one_line(
    command: list[str], url_id: str, tmp_path: FsPath, tracked_closes: list[bool]
) -> None:
    """A database that is down, or whose options the driver refuses, exits ``EX_CONFIG`` with one line and closes."""
    (tmp_path / "not-a-database.db").write_bytes(b"plain text, not a SQLite file" * 64)
    out, err = io.StringIO(), io.StringIO()
    url = _REFUSED_AT_FIRST_CONNECT[url_id].format(tmp=tmp_path)
    argv = [command[0], "--url", url, *command[1:]]
    assert _run(argv, stdout=out, stderr=err) == EX_CONFIG
    lines = err.getvalue().splitlines()
    assert len(lines) == 1, err.getvalue()
    assert lines[0].startswith(f"vfs {command[0]}: cannot open the database: ")
    assert "TOPSECRET_PW" not in err.getvalue()
    assert out.getvalue() == ""
    assert tracked_closes == [True]


def test_rebuild_unsupported_backend_exits_config(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A root storage without ``SupportsRebuild`` exits ``EX_CONFIG`` with a clear message."""
    monkeypatch.setattr(
        vfs.command_line,
        "kernel_from_url",
        lambda *_a, **_kw: AsyncVirtualFileSystem(storage=_NoRebuildStorage()),
    )
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", sqlite_url], stdout=out, stderr=err) == EX_CONFIG
    assert "does not support rebuild" in err.getvalue()


def test_rebuild_success_with_warnings_writes_both_streams(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A successful rebuild with warnings prints rendering counts to stdout and warnings to stderr."""
    warn_report = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=2),
        errors=[classified(ErrorKind.truncated, severity=Severity.warning, detail="partial")],
    )
    monkeypatch.setattr(vfs.command_line, "kernel_from_url", _mock_rebuild_router(monkeypatch, sqlite_url, warn_report))
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", sqlite_url], stdout=out, stderr=err) == EX_OK
    assert "rendered=2" in out.getvalue() and "vfs.budget_exhausted.truncated" in err.getvalue()


def test_rebuild_failure_exits_nonzero_with_errors_on_stderr(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed rebuild exits 1 and writes each error to stderr."""
    fail_report = Maintenance(
        ops=("rebuild",),
        errors=[classified(ErrorKind.conflict, detail="lease held")],
    )
    monkeypatch.setattr(vfs.command_line, "kernel_from_url", _mock_rebuild_router(monkeypatch, sqlite_url, fail_report))
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", sqlite_url], stdout=out, stderr=err) == 1
    assert "lease held" in err.getvalue()


# ---------------------------------------------------------------------------
# Output of a shell line
# ---------------------------------------------------------------------------


def test_write_run_output_renders_errors_when_stderr_empty() -> None:
    """``_write_run_output`` renders structured errors to stderr when a failed ``Run`` has empty stderr."""
    out, err = io.StringIO(), io.StringIO()
    _write_run_output(
        Run(ops=("cli",), exit_code=124, errors=[classified(ErrorKind.timeout, detail="deadline")]),
        stdout=out,
        stderr=err,
    )
    assert "deadline" in err.getvalue()


# ---------------------------------------------------------------------------
# vfs python-image, and the option that names its file
# ---------------------------------------------------------------------------


class _Saved(ImageDouble):
    """An image whose save writes one byte, or raises."""

    def __init__(self, broken: Exception | None = None) -> None:
        super().__init__()
        self._broken = broken

    def save(self, path: str) -> None:
        if self._broken is not None:
            raise self._broken
        FsPath(path).write_bytes(b"i")


@pytest.fixture
def maker(monkeypatch: pytest.MonkeyPatch) -> ProgramDouble:
    """What stands for wasiverse as the command makes an image."""
    made = ProgramDouble()
    made.make = _Saved
    monkeypatch.setattr(image_module, "shared_wasiverse", lambda: made)
    return made


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The keywords of each file system a command builds; the one it gets is in memory."""
    kernels: list[dict[str, Any]] = []

    def build(url: str, **asked: Any) -> AsyncVirtualFileSystem:
        kernels.append(asked)
        return AsyncVirtualFileSystem()

    monkeypatch.setattr(vfs.command_line, "kernel_from_url", build)
    return kernels


def test_python_image_prints_the_path_and_exits_0(
    maker: ProgramDouble, opened: list[dict[str, Any]], tmp_path: FsPath
) -> None:
    out, err = io.StringIO(), io.StringIO()
    path = tmp_path / "python.image"
    assert _run(["python-image", str(path)], stdout=out, stderr=err) == EX_OK
    assert (out.getvalue(), err.getvalue(), path.read_bytes()) == (f"{path}\n", "", b"i")
    assert [work.asked for work in maker.makings] == [("python", {"packages": True, "root": True})]
    assert opened == []


_NOT_SAVED = OSError("cache ancestor '/srv'\n  is writable by group or others")
_IMAGE_FAILURES: dict[str, tuple[Callable[[], ImageDouble], str]] = {
    "not-downloaded": (raising(NotDownloaded("run 'wasiverse download python' first")), "wasiverse download python"),
    "failed-making": (raising(SnapshotFailed("the engine broke")), "the engine broke"),
    "save-refused": (lambda: _Saved(_NOT_SAVED), "cache ancestor '/srv' is writable by group or others"),
    "no-words": (raising(MemoryError()), "MemoryError"),
}


@pytest.mark.parametrize(("make", "said"), _IMAGE_FAILURES.values(), ids=_IMAGE_FAILURES.keys())
def test_python_image_that_fails_prints_one_line_and_exits_78(
    maker: ProgramDouble, opened: list[dict[str, Any]], tmp_path: FsPath, make: Callable[[], ImageDouble], said: str
) -> None:
    maker.make = make
    out, err = io.StringIO(), io.StringIO()
    assert _run(["python-image", str(tmp_path / "python.image")], stdout=out, stderr=err) == EX_CONFIG == 78
    assert (out.getvalue(), err.getvalue().count("\n"), said in err.getvalue()) == ("", 1, True)
    assert err.getvalue().startswith("vfs python-image: ")
    assert opened == []


@pytest.mark.parametrize("words", [[], [" "]], ids=["none", "blank"])
def test_python_image_with_no_path_is_a_usage_error(maker: ProgramDouble, words: list[str]) -> None:
    out, err = io.StringIO(), io.StringIO()
    assert _run(["python-image", *words], stdout=out, stderr=err) == EX_USAGE
    assert (out.getvalue(), err.getvalue().startswith("vfs python-image: "), maker.makings) == ("", True, [])


@pytest.mark.parametrize(
    ("flag", "variable", "handed"),
    [(["--python-image", "/a"], "/b", "/a"), ([], "/b", "/b"), ([], None, None), (["--python-image", " "], None, None)],
    ids=["flag", "variable", "neither", "blank"],
)
def test_serve_and_sh_take_the_image_by_flag_and_variable(
    monkeypatch: pytest.MonkeyPatch,
    opened: list[dict[str, Any]],
    flag: list[str],
    variable: str | None,
    handed: str | None,
) -> None:
    if variable is not None:
        monkeypatch.setenv("VFS_PYTHON_IMAGE", variable)
    out, err = io.StringIO(), io.StringIO()
    url = ["--url", "sqlite+aiosqlite:///:memory:", *flag]
    assert _run(["sh", *url, "-c", "true"], stdout=out, stderr=err) == EX_OK, err.getvalue()
    # The server over an open store is refused once the file system is built, so nothing is served.
    assert _run(["serve", *url, "--as", "alice"], stdout=out, stderr=err) == EX_CONFIG
    assert [asked["python_image"] for asked in opened] == [handed, handed]
