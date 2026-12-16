"""Tests for the serve command: ``vfs serve`` and ``python -m vfs.mcp``, from options to a running transport."""

from __future__ import annotations

import asyncio
import importlib
import io
import signal
import subprocess
import sys
import warnings
from typing import TYPE_CHECKING, Any, NamedTuple

import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

import vfs.command_line
import vfs.mcp.command
from tests.support import command_line as command_line_support
from tests.support.tokens import other_private_key, private_key, public_pem
from vfs import InMemoryStorage, tool
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.cli import _run
from vfs.command_line import EX_CONFIG, EX_OK, EX_USAGE
from vfs.mcp import HttpTransport, PyJWTVerifier, StdioTransport
from vfs.mcp.command import MAX_KEY_FILE_BYTES, main
from vfs.storage.backends import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path as FsPath


class _KeyFiles(NamedTuple):
    """Temporary PEM fixtures for HTTP JWT verification tests."""

    k1: FsPath
    k2: FsPath
    bad: FsPath
    huge: FsPath
    missing: FsPath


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
def key_files(tmp_path: FsPath) -> _KeyFiles:
    """Write valid, corrupt, and oversized key files under ``tmp_path``."""
    k1 = tmp_path / "k1.pem"
    k2 = tmp_path / "k2.pem"
    k1.write_bytes(public_pem(private_key()))
    k2.write_bytes(public_pem(other_private_key()))
    bad = tmp_path / "bad.pem"
    bad.write_bytes(b"SECRET_NOT_A_PEM_BYTES_12345")
    huge = tmp_path / "huge.pem"
    huge.write_bytes(b"X" * (MAX_KEY_FILE_BYTES + 1))
    return _KeyFiles(k1=k1, k2=k2, bad=bad, huge=huge, missing=tmp_path / "does-not-exist.pem")


@pytest.fixture
def captured_serve(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Patch the serve command's ``serve`` to record kwargs without starting a transport."""
    captured: list[dict[str, Any]] = []

    async def fake_serve(_fs: AsyncVirtualFileSystem, **kwargs: Any) -> None:
        captured.append(kwargs)

    monkeypatch.setattr(vfs.mcp.command, "serve", fake_serve)
    return captured


@pytest.fixture
def tracked_closes(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Record ``True`` each time a router a command opened is closed."""
    return command_line_support.track_closes(monkeypatch)


@pytest.fixture
def no_resource_warnings() -> Iterator[None]:
    """Assert that a test emits zero ``ResourceWarning`` records."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        yield
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


# ---------------------------------------------------------------------------
# vfs serve: safety refusals, lifecycle, and transport wiring
# ---------------------------------------------------------------------------


def test_serve_refuses_system_principal_before_opening_storage(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--as system`` exits ``EX_USAGE`` with zero stdout bytes and zero storage or transport calls."""
    router_calls = 0
    real_router = vfs.command_line.kernel_from_url

    def spy_router(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        nonlocal router_calls
        router_calls += 1
        return real_router(*args, **kwargs)

    serve_calls: list[dict[str, Any]] = []
    transport_starts = 0
    serve_mod = sys.modules["vfs.mcp.serve"]
    real_serve = vfs.mcp.command.serve

    async def spy_serve(fs: AsyncVirtualFileSystem, **kwargs: Any) -> None:
        serve_calls.append(kwargs)
        await real_serve(fs, **kwargs)

    async def spy_stdio_run(*_args: Any, **_kwargs: Any) -> None:
        nonlocal transport_starts
        transport_starts += 1

    monkeypatch.setattr(vfs.command_line, "kernel_from_url", spy_router)
    monkeypatch.setattr(vfs.mcp.command, "serve", spy_serve)
    monkeypatch.setattr(serve_mod, "_serve_stdio", spy_stdio_run)

    out, err = io.StringIO(), io.StringIO()
    code = _run(["serve", "--url", sqlite_url, "--transport", "stdio", "--as", "system"], stdout=out, stderr=err)
    assert code == EX_USAGE
    assert out.getvalue() == ""
    assert "system" in err.getvalue().lower()
    assert router_calls == 0
    assert serve_calls == []
    assert transport_starts == 0


def test_serve_refuses_open_mount_before_starting_transport(
    sqlite_db_path: FsPath,
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default-open SQLite DB and nested ``/contrib`` contribute posture exit ``EX_CONFIG`` before transport."""

    async def _seed_nested() -> None:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(sqlite_db_path), posture="read_write"))
        try:
            res = await fs.set_posture("/contrib", "contribute", authority=Authority.system())
            assert res.success is True
        finally:
            await fs.close()

    asyncio.run(_seed_nested())

    transport_starts = 0
    serve_mod = sys.modules["vfs.mcp.serve"]

    async def spy_stdio_run(*_args: Any, **_kwargs: Any) -> None:
        nonlocal transport_starts
        transport_starts += 1

    monkeypatch.setattr(serve_mod, "_serve_stdio", spy_stdio_run)

    out, err = io.StringIO(), io.StringIO()
    code = _run(["serve", "--url", sqlite_url, "--transport", "stdio", "--as", "alice"], stdout=out, stderr=err)
    assert code == EX_CONFIG
    assert out.getvalue() == ""
    assert "/" in err.getvalue() and "/contrib" in err.getvalue()
    assert transport_starts == 0


def test_serve_allow_open_passes_stdio_transport(
    sqlite_url: str,
    captured_serve: list[dict[str, Any]],
    tracked_closes: list[bool],
) -> None:
    """``--allow-open`` forwards ``StdioTransport`` with ``allow_open=True``, user authority, and closes ``fs``."""
    out, err = io.StringIO(), io.StringIO()
    code = _run(
        ["serve", "--url", sqlite_url, "--transport", "stdio", "--as", "alice", "--allow-open"],
        stdout=out,
        stderr=err,
    )
    assert code == EX_OK
    assert out.getvalue() == "" and err.getvalue() == ""
    assert len(captured_serve) == 1
    cfg = captured_serve[0]["transport"]
    assert isinstance(cfg, StdioTransport)
    assert cfg.allow_open is True
    assert cfg.authority == Authority.of(Principal("alice", kind="user"))
    assert tracked_closes == [True]


@pytest.mark.parametrize(
    "exc_cls", [KeyboardInterrupt, asyncio.CancelledError], ids=["keyboard-interrupt", "cancelled"]
)
def test_serve_graceful_signal_exits_ok(
    exc_cls: type[BaseException],
    sqlite_url: str,
    tracked_closes: list[bool],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``KeyboardInterrupt`` and ``CancelledError`` during serve exit ``EX_OK`` after closing ``fs``."""

    async def fake_serve_interrupt(_fs: AsyncVirtualFileSystem, **_kwargs: Any) -> None:
        raise exc_cls

    monkeypatch.setattr(vfs.mcp.command, "serve", fake_serve_interrupt)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", sqlite_url, "--as", "anon", "--allow-open"], stdout=out, stderr=err) == EX_OK
    assert tracked_closes == [True]


def test_serve_runtime_error_exits_nonzero(
    sqlite_url: str,
    tracked_closes: list[bool],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ``RuntimeError`` from ``serve`` prints its message, exits 1, and closes ``fs``."""

    async def fake_serve_runtime(_fs: AsyncVirtualFileSystem, **_kwargs: Any) -> None:
        raise RuntimeError("inspection failed")

    monkeypatch.setattr(vfs.mcp.command, "serve", fake_serve_runtime)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", sqlite_url, "--as", "anon", "--allow-open"], stdout=out, stderr=err) == 1
    assert "inspection failed" in err.getvalue()
    assert tracked_closes == [True]


def test_serve_sync_driver_exits_config() -> None:
    """Sync SQLite driver URLs exit ``EX_CONFIG`` with zero stdout."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", "sqlite:///sync.db", "--as", "alice"], stdout=out, stderr=err) == EX_CONFIG
    assert out.getvalue() == "" and "sqlite+aiosqlite" in err.getvalue()


def test_serve_missing_mcp_extra_exits_config(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing ``vfs.mcp.command`` dependency exits ``EX_CONFIG`` naming ``vfs-py[mcp]`` with empty stdout."""
    real_import = importlib.import_module
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name, package=None: (
            (_ for _ in ()).throw(ModuleNotFoundError("no vfs.mcp.command"))
            if name == "vfs.mcp.command"
            else real_import(name, package)
        ),
    )
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", sqlite_url, "--as", "alice"], stdout=out, stderr=err) == EX_CONFIG
    assert out.getvalue() == "" and "vfs-py[mcp]" in err.getvalue()


# ---------------------------------------------------------------------------
# vfs serve: HTTP flags, key files, env fallbacks, and validation
# ---------------------------------------------------------------------------


def test_serve_http_explicit_flags_configure_transport(
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
) -> None:
    """Single bare key with zero leeway and explicit HTTP flags builds ``HttpTransport``."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "http",
            "--host",
            "0.0.0.0",
            "--port",
            "9000",
            "--tools",
            "read,ls",
            "--allow-anonymous",
            "--issuer",
            "https://iss.test",
            "--audience",
            "https://aud.test",
            "--public-key",
            str(key_files.k1),
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_OK and out.getvalue() == "" and err.getvalue() == ""
    cfg = captured_serve[-1]["transport"]
    assert isinstance(cfg, HttpTransport)
    assert cfg.host == "0.0.0.0"
    assert cfg.port == 9000
    assert cfg.tools == frozenset({"read", "ls"})
    assert cfg.allow_anonymous is True
    assert isinstance(cfg.token_verifier, PyJWTVerifier)


def test_serve_http_env_fallbacks_configure_transport(
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``VFS_URL``, ``VFS_SCHEMA``, ``VFS_EMBEDDER``, and ``VFS_JWT_*`` supply HTTP serve defaults."""
    monkeypatch.setenv("VFS_URL", sqlite_url)
    monkeypatch.setenv("VFS_SCHEMA", "app")
    monkeypatch.setenv("VFS_EMBEDDER", "hash:32")
    monkeypatch.setenv("VFS_JWT_ISSUER", "https://iss.env")
    monkeypatch.setenv("VFS_JWT_AUDIENCE", "https://aud.env")
    monkeypatch.setenv("VFS_JWT_PUBLIC_KEY_FILE", str(key_files.k1))
    monkeypatch.setenv("VFS_JWT_LEEWAY", "30")

    async def _opens(_fs: AsyncVirtualFileSystem) -> None:
        return None

    # SQLite has no schema named app; this test reads the settings, not the database.
    monkeypatch.setattr(vfs.mcp.command, "open_database", _opens)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--transport", "http"], stdout=out, stderr=err) == EX_OK
    cfg = captured_serve[-1]["transport"]
    assert isinstance(cfg, HttpTransport) and isinstance(cfg.token_verifier, PyJWTVerifier)


def test_serve_http_repeated_bare_keys_with_leeway(
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
) -> None:
    """Repeated bare ``--public-key`` flags with ``--leeway`` build a multi-key verifier."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "http",
            "--issuer",
            "https://iss.test",
            "--audience",
            "https://aud.test",
            "--public-key",
            str(key_files.k1),
            "--public-key",
            str(key_files.k2),
            "--leeway",
            "15",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_OK
    cfg = captured_serve[-1]["transport"]
    assert isinstance(cfg, HttpTransport) and isinstance(cfg.token_verifier, PyJWTVerifier)


def test_serve_http_kid_mapping_with_verbs_tools(
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
) -> None:
    """``kid=path`` key mapping mode with ``--tools verbs`` configures ``HttpTransport``."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "http",
            "--issuer",
            "https://iss.test",
            "--audience",
            "https://aud.test",
            "--public-key",
            f"k1={key_files.k1}",
            "--public-key",
            f"k2={key_files.k2}",
            "--tools",
            "verbs",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_OK
    cfg = captured_serve[-1]["transport"]
    assert isinstance(cfg, HttpTransport)
    assert cfg.tools == "verbs"


def test_serve_stdio_actor_builds_delegated_authority(
    sqlite_url: str,
    captured_serve: list[dict[str, Any]],
) -> None:
    """``--actor`` on stdio produces ``Authority.on_behalf_of(..., actor=Principal(..., kind='service'))``."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "stdio",
            "--as",
            "alice",
            "--actor",
            "svc-bridge",
            "--tools",
            "cli",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_OK
    expected_auth = Authority.on_behalf_of(
        {Principal("alice", kind="user")},
        actor=Principal("svc-bridge", kind="service"),
    )
    cfg = captured_serve[-1]["transport"]
    assert isinstance(cfg, StdioTransport)
    assert cfg.authority == expected_auth
    assert cfg.tools == "cli"


def _http_argv(url: str, *extra: str) -> list[str]:
    return ["serve", "--url", url, "--transport", "http", "--issuer", "i", "--audience", "a", *extra]


_SERVE_USAGE_CASES: dict[str, Callable[[str, _KeyFiles], list[str]]] = {
    "missing-url": lambda _u, _k: ["serve"],
    "missing-as-on-stdio": lambda u, _k: ["serve", "--url", u],
    "http-flag-on-stdio": lambda u, _k: ["serve", "--url", u, "--as", "alice", "--host", "127.0.0.1"],
    "actor-with-anon": lambda u, _k: ["serve", "--url", u, "--as", "anon", "--actor", "svc"],
    "actor-with-padded-anon": lambda u, _k: ["serve", "--url", u, "--as", " anon\t", "--actor", "svc"],
    "invalid-principal": lambda u, _k: ["serve", "--url", u, "--as", "group:eng"],
    "invalid-actor": lambda u, _k: ["serve", "--url", u, "--as", "alice", "--actor", "system"],
    "blank-tools": lambda u, _k: ["serve", "--url", u, "--as", "alice", "--tools", ""],
    "empty-tool-entry": lambda u, _k: ["serve", "--url", u, "--as", "alice", "--tools", "read,,ls"],
    "cli-plus-verb-on-stdio": lambda u, _k: ["serve", "--url", u, "--as", "alice", "--tools", "cli,read"],
    "as-on-http": lambda u, _k: ["serve", "--url", u, "--transport", "http", "--as", "alice"],
    "blank-host": lambda u, _k: ["serve", "--url", u, "--transport", "http", "--host", "   "],
    "bad-port-syntax": lambda u, _k: ["serve", "--url", u, "--transport", "http", "--port", "abc"],
    "port-out-of-range": lambda u, _k: ["serve", "--url", u, "--transport", "http", "--port", "70000"],
    "missing-issuer": lambda u, _k: ["serve", "--url", u, "--transport", "http"],
    "missing-audience": lambda u, _k: ["serve", "--url", u, "--transport", "http", "--issuer", "i"],
    "missing-public-key": lambda u, _k: _http_argv(u),
    "mixed-bare-and-kid": lambda u, k: _http_argv(u, "--public-key", str(k.k1), "--public-key", f"k2={k.k2}"),
    "blank-bare-key": lambda u, _k: _http_argv(u, "--public-key", "   "),
    "blank-kid": lambda u, _k: _http_argv(u, "--public-key", "=onlypath"),
    "duplicate-kid": lambda u, k: _http_argv(u, "--public-key", f"k1={k.k1}", "--public-key", f"k1={k.k2}"),
    "non-float-leeway": lambda u, k: _http_argv(u, "--public-key", str(k.k1), "--leeway", "not-a-float"),
    "unknown-flag": lambda _u, _k: ["--unknown-flag"],
}


@pytest.mark.parametrize("build_argv", _SERVE_USAGE_CASES.values(), ids=_SERVE_USAGE_CASES.keys())
def test_serve_usage_errors_exit_usage(
    build_argv: Callable[[str, _KeyFiles], list[str]],
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
) -> None:
    """Invalid ``serve`` CLI flag combinations exit ``EX_USAGE`` with zero stdout."""
    out, err = io.StringIO(), io.StringIO()
    argv = build_argv(sqlite_url, key_files)
    assert _run(argv, stdout=out, stderr=err) == EX_USAGE
    assert out.getvalue() == ""
    assert err.getvalue()


@pytest.mark.parametrize(
    ("argv", "reported"),
    [
        (["serve", "--bogus"], "vfs: unrecognized arguments: --bogus\n"),
        (["serve", "--url", "u", "--bogus", "x", "extra"], "vfs: unrecognized arguments: --bogus x extra\n"),
        (["serve", "--transport", "ws"], "vfs serve: argument --transport: invalid choice: 'ws'"),
    ],
    ids=["unknown-flag", "unknown-flag-and-positional", "bad-choice"],
)
def test_serve_reports_an_argument_it_cannot_read_as_vfs_did(
    argv: list[str], reported: str, captured_serve: list[dict[str, Any]]
) -> None:
    """An argument the serve command does not know is reported by ``vfs`` itself; a bad value by ``vfs serve``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(argv, stdout=out, stderr=err) == EX_USAGE
    assert out.getvalue() == ""
    assert err.getvalue().startswith(reported)
    assert captured_serve == []


def test_vfs_serve_help_is_the_serve_command_help() -> None:
    """``vfs serve --help`` prints the serve command's options under the program name ``vfs serve``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--help"], stdout=out, stderr=err) == EX_OK
    assert out.getvalue().startswith("usage: vfs serve [-h] [--url URL]")
    assert "--transport {stdio,http}" in out.getvalue()
    assert err.getvalue() == ""


@pytest.mark.parametrize(
    "stated",
    [
        ["--host", "127.0.0.1"],
        ["--port", "8000"],
        ["--allow-anonymous"],
        ["--issuer", "i"],
        ["--audience", "a"],
        ["--public-key", "key.pem"],
        ["--leeway", "0"],
    ],
    ids=lambda stated: stated[0],
)
def test_serve_stdio_refuses_each_http_flag_by_name(
    stated: list[str], sqlite_url: str, captured_serve: list[dict[str, Any]]
) -> None:
    out, err = io.StringIO(), io.StringIO()
    argv = ["serve", "--url", sqlite_url, "--transport", "stdio", "--as", "alice", *stated]
    assert _run(argv, stdout=out, stderr=err) == EX_USAGE
    assert f"{stated[0]} may only be used with --transport http" in err.getvalue()
    assert captured_serve == []


@pytest.mark.parametrize("transport", ["stdio", "http"])
def test_serve_hands_every_setting_to_serve_inside_the_transport_value(
    transport: str, sqlite_url: str, key_files: _KeyFiles, captured_serve: list[dict[str, Any]]
) -> None:
    out, err = io.StringIO(), io.StringIO()
    argv = (
        ["serve", "--url", sqlite_url, "--transport", "stdio", "--as", "alice", "--allow-open"]
        if transport == "stdio"
        else _http_argv(sqlite_url, "--public-key", str(key_files.k1), "--host", "127.0.0.1", "--port", "8123")
    )
    assert _run(argv, stdout=out, stderr=err) == EX_OK
    assert [set(call) for call in captured_serve] == [{"transport"}]


_HTTP_CONFIG_CASES: dict[str, Callable[[_KeyFiles], list[str]]] = {
    "negative-leeway": lambda k: ["--public-key", str(k.k1), "--leeway", "-1"],
    "leeway-over-max": lambda k: ["--public-key", str(k.k1), "--leeway", "301"],
    "nan-leeway": lambda k: ["--public-key", str(k.k1), "--leeway", "nan"],
    "corrupt-bare-key": lambda k: ["--public-key", str(k.bad)],
    "corrupt-mapped-key": lambda k: ["--public-key", f"k1={k.bad}"],
    "oversize-key": lambda k: ["--public-key", str(k.huge)],
    "missing-key": lambda k: ["--public-key", str(k.missing)],
    "too-many-keys": lambda k: [arg for i in range(9) for arg in ("--public-key", f"k{i}={k.k1}")],
}


@pytest.mark.parametrize("build_extra", _HTTP_CONFIG_CASES.values(), ids=_HTTP_CONFIG_CASES.keys())
def test_serve_http_config_errors_exit_config(
    build_extra: Callable[[_KeyFiles], list[str]],
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
) -> None:
    """Out-of-range leeway, too many keys, or unreadable/corrupt key files exit ``EX_CONFIG`` without leaking bytes."""
    extra = build_extra(key_files)
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        ["serve", "--url", sqlite_url, "--transport", "http", "--issuer", "i", "--audience", "a", *extra],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG
    assert out.getvalue() == ""
    assert "SECRET_NOT_A_PEM_BYTES_12345" not in err.getvalue()
    if str(key_files.bad) in " ".join(extra):
        assert str(key_files.bad) in err.getvalue()


def test_serve_http_corrupt_rotated_key_names_offending_file(
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
) -> None:
    """Multi-key rotation with a corrupt second key names only the offending path and never echoes PEM bytes."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            f"k1={key_files.k1}",
            "--public-key",
            f"k2={key_files.bad}",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG and out.getvalue() == ""
    assert str(key_files.bad) in err.getvalue()
    assert "SECRET_NOT_A_PEM_BYTES_12345" not in err.getvalue()


def test_serve_http_non_pem_verifier_error_reports_verifier_message(
    sqlite_url: str,
    key_files: _KeyFiles,
    captured_serve: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-PEM ``PyJWTVerifier`` configuration rejection surfaces the verifier's message."""
    real_verifier = vfs.mcp.command.PyJWTVerifier

    def _reject_once(*, issuer: str, audience: str, **kwargs: Any) -> Any:
        if issuer == "bad-iss":
            raise ValueError("bad issuer config")
        return real_verifier(issuer=issuer, audience=audience, **kwargs)

    monkeypatch.setattr(vfs.mcp.command, "PyJWTVerifier", _reject_once)
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "http",
            "--issuer",
            "bad-iss",
            "--audience",
            "a",
            "--public-key",
            str(key_files.k1),
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG and "bad issuer config" in err.getvalue()


def test_serve_over_limit_leeway_reports_verifier_message(
    sqlite_url: str,
    key_files: _KeyFiles,
) -> None:
    """Leeway above 300 seconds exits ``EX_CONFIG`` with the verifier bounds message."""
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            sqlite_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            str(key_files.k1),
            "--leeway",
            "301",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG
    assert "a token verifier needs a finite leeway between 0 and 300 seconds" in err.getvalue()


def test_serve_over_limit_public_keys_reports_verifier_message(
    sqlite_url: str,
    key_files: _KeyFiles,
) -> None:
    """More than 8 public keys exits ``EX_CONFIG`` with the verifier key-count message."""
    out, err = io.StringIO(), io.StringIO()
    nine_keys = [arg for i in range(9) for arg in ("--public-key", f"k{i}={key_files.k1}")]
    rc = _run(
        ["serve", "--url", sqlite_url, "--transport", "http", "--issuer", "i", "--audience", "a", *nine_keys],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG
    assert "a token verifier needs between 1 and 8 public_keys" in err.getvalue()


# ---------------------------------------------------------------------------
# python -m vfs.mcp
# ---------------------------------------------------------------------------


def test_main_help_prints_transport_flag() -> None:
    """``main(['--help'])`` exits ``EX_OK`` and prints ``--transport``."""
    out, err = io.StringIO(), io.StringIO()
    assert main(["--help"], stdout=out, stderr=err) == EX_OK
    assert "--transport" in out.getvalue()


def test_main_refuses_system_principal(sqlite_url: str) -> None:
    """``main`` refuses ``--as system`` with ``EX_USAGE``."""
    out, err = io.StringIO(), io.StringIO()
    assert main(["--url", sqlite_url, "--transport", "stdio", "--as", "system"], stdout=out, stderr=err) == (EX_USAGE)


def test_main_serves_a_checked_line_as_vfs_serve_does(
    sqlite_url: str, captured_serve: list[dict[str, Any]], tracked_closes: list[bool]
) -> None:
    """``main`` hands a line that passes its checks to the server, with the transport ``vfs serve`` builds."""
    argv = ["--url", sqlite_url, "--as", "alice", "--allow-open", "--tools", "verbs"]
    out, err = io.StringIO(), io.StringIO()
    assert main(argv, stdout=out, stderr=err) == EX_OK
    assert _run(["serve", *argv], stdout=out, stderr=err) == EX_OK
    assert out.getvalue() == "" and err.getvalue() == ""
    by_main, by_vfs = (captured["transport"] for captured in captured_serve)
    expected = StdioTransport(authority=Authority.of(Principal("alice", kind="user")), tools="verbs", allow_open=True)
    assert by_main == by_vfs == expected
    assert tracked_closes == [True, True]


def test_python_m_vfs_mcp_help_matches_serve_help() -> None:
    """``python -m vfs.mcp --help`` exits ``EX_OK`` with ``--transport`` on stdout."""
    proc = subprocess.run(
        [sys.executable, "-m", "vfs.mcp", "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == EX_OK and "--transport" in proc.stdout


def test_python_m_vfs_mcp_refuses_system_principal(sqlite_url: str) -> None:
    """``python -m vfs.mcp --as system`` exits ``EX_USAGE`` with empty stdout."""
    proc = subprocess.run(
        [sys.executable, "-m", "vfs.mcp", "--url", sqlite_url, "--transport", "stdio", "--as", "system"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == EX_USAGE
    assert proc.stdout == ""
    assert "system" in proc.stderr.lower()


def test_mcp_main_module_imports_the_serve_command_main() -> None:
    """Importing ``vfs.mcp.__main__`` wires its entry point directly to ``vfs.mcp.command.main``."""
    main_mod = importlib.import_module("vfs.mcp.__main__")
    assert main_mod.main is main


async def test_serve_stdio_exposes_cli_tool_by_default(
    sqlite_url: str,
    no_resource_warnings: None,
) -> None:
    """``python -m vfs.mcp`` over real stdio serves only the ``cli`` tool by default."""
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "vfs.mcp",
            "--url",
            sqlite_url,
            "--transport",
            "stdio",
            "--as",
            "alice",
            "--posture",
            "read",
            "--embedder",
            "hash:64",
        ],
    )
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        listed = await session.list_tools()
        assert [tool.name for tool in listed.tools] == ["cli"]


async def test_serve_stdio_verbs_flag_exposes_all_agent_verbs(
    sqlite_url: str,
    no_resource_warnings: None,
) -> None:
    """``python -m vfs.mcp --tools verbs`` over real stdio serves 22 agent verbs without ``cli``."""
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "vfs.mcp",
            "--url",
            sqlite_url,
            "--transport",
            "stdio",
            "--as",
            "alice",
            "--posture",
            "read",
            "--tools",
            "verbs",
        ],
    )
    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        listed = await session.list_tools()
        assert len(listed.tools) == 23
        names = {tool.name for tool in listed.tools}
        assert "exec" in names
        assert "cli" not in names


async def test_run_serve_async_handles_unsupported_sigterm(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_run_serve_async`` degrades cleanly when ``add_signal_handler`` raises ``NotImplementedError``."""
    loop = asyncio.get_running_loop()
    monkeypatch.setattr(
        loop,
        "add_signal_handler",
        lambda *_a, **_kw: (_ for _ in ()).throw(NotImplementedError("win")),
    )
    fs = vfs.command_line.kernel_from_url(sqlite_url)

    async def _serves(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(vfs.mcp.command, "serve", _serves)
    await vfs.mcp.command._run_serve_async(fs, StdioTransport(authority=Authority.anonymous(), allow_open=True))
    assert signal.SIGTERM is not None


def test_the_command_line_exits_78_with_the_tools_named(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``vfs serve`` exits 78 naming open tools on stderr with zero stdout when ``open_kernel`` holds tools."""

    @tool
    def deploy(env: str) -> str:
        """Deploy the service."""
        return env

    @tool
    def alpha(x: str) -> str:
        """Alpha helper."""
        return x

    def fake_open_kernel(*_args: Any, **_kwargs: Any) -> AsyncVirtualFileSystem:
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
        fs.add_tool(deploy)
        fs.add_tool(alpha)
        return fs

    monkeypatch.setattr(vfs.mcp.command, "open_kernel", fake_open_kernel)

    out, err = io.StringIO(), io.StringIO()
    code = _run(["serve", "--url", sqlite_url, "--transport", "stdio", "--as", "alice"], stdout=out, stderr=err)
    assert code == EX_CONFIG
    assert out.getvalue() == ""
    err_text = err.getvalue()
    assert "a caller with no name could call: /bin/alpha, /bin/deploy; pass allow_open=True to override" in err_text
