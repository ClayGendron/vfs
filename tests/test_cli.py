"""Tests for the ``vfs`` CLI (``serve``, ``sh``, ``rebuild``) and ``python -m vfs.mcp``."""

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
from sqlalchemy import event

import vfs.cli
import vfs.mcp
from tests.support.tokens import other_private_key, private_key, public_pem
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.cli import EX_CONFIG, EX_OK, EX_USAGE, MAX_KEY_FILE_BYTES, _main_serve, _parse_principal_authority, _run, main
from vfs.mcp import HttpTransport, PyJWTVerifier, StdioTransport
from vfs.models import EntryRow
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Maintenance, RenderingReport, Rows, Run
from vfs.storage.backends import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path as FsPath


_VFS_ENV_KEYS = (
    "VFS_URL",
    "VFS_SCHEMA",
    "VFS_EMBEDDER",
    "VFS_JWT_ISSUER",
    "VFS_JWT_AUDIENCE",
    "VFS_JWT_PUBLIC_KEY_FILE",
    "VFS_JWT_LEEWAY",
)


class _TtyStringIO(io.StringIO):
    """Stream stub reporting ``isatty() == True`` for interactive REPL tests."""

    def isatty(self) -> bool:
        return True


class _KeyFiles(NamedTuple):
    """Temporary PEM fixtures for HTTP JWT verification tests."""

    k1: FsPath
    k2: FsPath
    bad: FsPath
    huge: FsPath
    missing: FsPath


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
    for key in _VFS_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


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
    """Patch ``vfs.mcp.serve`` to record kwargs without starting a transport."""
    captured: list[dict[str, Any]] = []

    async def fake_serve(_fs: AsyncVirtualFileSystem, **kwargs: Any) -> None:
        captured.append(kwargs)

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve)
    return captured


@pytest.fixture
def tracked_closes(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Wrap ``vfs.cli.kernel_from_url`` so every router records when ``close()`` runs."""
    closed_flags: list[bool] = []
    real_router = vfs.cli.kernel_from_url

    def spy_router_track_close(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        fs = real_router(*args, **kwargs)
        orig_close = fs.close

        async def _tracked_close() -> None:
            closed_flags.append(True)
            await orig_close()

        monkeypatch.setattr(fs, "close", _tracked_close)
        return fs

    monkeypatch.setattr(vfs.cli, "kernel_from_url", spy_router_track_close)
    return closed_flags


@pytest.fixture
def no_resource_warnings() -> Iterator[None]:
    """Assert that a test emits zero ``ResourceWarning`` records."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        yield
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


def _mock_rebuild_router(
    monkeypatch: pytest.MonkeyPatch,
    db_url: str,
    report: Maintenance,
) -> Callable[..., AsyncVirtualFileSystem]:
    real_router = vfs.cli.kernel_from_url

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
    real_router = vfs.cli.kernel_from_url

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

    monkeypatch.setattr(vfs.cli, "kernel_from_url", _kb_router)


# ---------------------------------------------------------------------------
# vfs serve: safety refusals, lifecycle, and transport wiring
# ---------------------------------------------------------------------------


def test_serve_refuses_system_principal_before_opening_storage(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--as system`` exits ``EX_USAGE`` with zero stdout bytes and zero storage or transport calls."""
    router_calls = 0
    real_router = vfs.cli.kernel_from_url

    def spy_router(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        nonlocal router_calls
        router_calls += 1
        return real_router(*args, **kwargs)

    serve_calls: list[dict[str, Any]] = []
    transport_starts = 0
    serve_mod = sys.modules["vfs.mcp.serve"]
    real_serve = vfs.mcp.serve

    async def spy_serve(fs: AsyncVirtualFileSystem, **kwargs: Any) -> None:
        serve_calls.append(kwargs)
        await real_serve(fs, **kwargs)

    async def spy_stdio_run(*_args: Any, **_kwargs: Any) -> None:
        nonlocal transport_starts
        transport_starts += 1

    monkeypatch.setattr(vfs.cli, "kernel_from_url", spy_router)
    monkeypatch.setattr(vfs.mcp, "serve", spy_serve)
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

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve_interrupt)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", sqlite_url, "--as", "anon", "--allow-open"], stdout=out, stderr=err) == EX_OK
    assert tracked_closes == [True]


def test_serve_runtime_error_exits_nonzero(
    sqlite_url: str,
    tracked_closes: list[bool],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ``RuntimeError`` from ``vfs.mcp.serve`` prints its message, exits 1, and closes ``fs``."""

    async def fake_serve_runtime(_fs: AsyncVirtualFileSystem, **_kwargs: Any) -> None:
        raise RuntimeError("inspection failed")

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve_runtime)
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
    """Missing ``vfs.mcp`` dependency exits ``EX_CONFIG`` naming ``vfs-py[mcp]`` with empty stdout."""
    real_import = importlib.import_module
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name, package=None: (
            (_ for _ in ()).throw(ModuleNotFoundError("no vfs.mcp"))
            if name == "vfs.mcp"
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
    monkeypatch.setattr(vfs.cli, "_open_database", _opens)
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
    real_verifier = vfs.mcp.PyJWTVerifier

    def _reject_once(*, issuer: str, audience: str, **kwargs: Any) -> Any:
        if issuer == "bad-iss":
            raise ValueError("bad issuer config")
        return real_verifier(issuer=issuer, audience=audience, **kwargs)

    monkeypatch.setattr(vfs.mcp, "PyJWTVerifier", _reject_once)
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
# Entry points and python -m vfs.mcp delegation
# ---------------------------------------------------------------------------


def test_cli_version_prints_package_version() -> None:
    """``vfs --version`` prints the ``vfs <version>`` banner via both ``_run`` and ``main``."""
    out, err = io.StringIO(), io.StringIO()
    assert _run(["--version"], stdout=out, stderr=err) == EX_OK
    assert out.getvalue().startswith("vfs ")
    assert main(["--version"]) == EX_OK


def test_main_serve_help_prints_transport_flag() -> None:
    """``_main_serve(['--help'])`` exits ``EX_OK`` and prints ``--transport``."""
    out, err = io.StringIO(), io.StringIO()
    assert _main_serve(["--help"], stdout=out, stderr=err) == EX_OK
    assert "--transport" in out.getvalue()


def test_main_serve_refuses_system_principal(sqlite_url: str) -> None:
    """``_main_serve`` refuses ``--as system`` with ``EX_USAGE``."""
    out, err = io.StringIO(), io.StringIO()
    assert _main_serve(["--url", sqlite_url, "--transport", "stdio", "--as", "system"], stdout=out, stderr=err) == (
        EX_USAGE
    )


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


def test_mcp_main_module_imports_main_serve() -> None:
    """Importing ``vfs.mcp.__main__`` wires its entry point directly to ``vfs.cli._main_serve``."""
    main_mod = importlib.import_module("vfs.mcp.__main__")
    assert main_mod._main_serve is _main_serve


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
        assert len(listed.tools) == 22
        assert "cli" not in {tool.name for tool in listed.tools}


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


@pytest.mark.parametrize("padded", [" anon ", "anon\n", "\tanon"])
def test_a_name_is_stripped_before_it_is_compared_with_the_anonymous_name(padded: str) -> None:
    """A padded anonymous name is the anonymous caller, as a padded system name is the system one."""
    assert _parse_principal_authority(padded).actor.kind == "anonymous"
    with pytest.raises(ValueError, match="--actor requires a named non-anonymous"):
        _parse_principal_authority(padded, actor="svc")
    with pytest.raises(ValueError, match="never run as system"):
        _parse_principal_authority(padded.replace("anon", "system"))
    assert {subject.sub for subject in _parse_principal_authority(" alice ").subjects} == {" alice "}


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


@pytest.mark.parametrize("url_id", sorted(_REFUSED_AT_FIRST_CONNECT))
@pytest.mark.parametrize(
    "command", [["sh", "-c", "ls /"], ["rebuild"], ["serve", "--transport", "stdio", "--as", "alice"]]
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


async def _statements_of_a_first_verb(url: str, *, opened: bool) -> list[str]:
    """The statements a fresh SQLite database sees for one ``ls``, with or without the start-up check before it."""
    fs = vfs.cli.kernel_from_url(url)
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
            assert await vfs.cli._open_database(fs) is None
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
    fs = vfs.cli.kernel_from_url("postgresql+asyncpg://user:TOPSECRET_PW@127.0.0.1:1/db")
    root = fs.mounts()[0].storage

    async def _refuses() -> Any:
        msg = "bad option for user:TOPSECRET_PW\nsecond line"
        raise ValueError(msg)

    monkeypatch.setattr(root, "first_touch", _refuses)
    try:
        assert await vfs.cli._open_database(fs) == "cannot open the database: bad option for user:*** second line"
    finally:
        await fs.close()


def test_rebuild_unsupported_backend_exits_config(
    sqlite_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A root storage without ``SupportsRebuild`` exits ``EX_CONFIG`` with a clear message."""
    monkeypatch.setattr(
        vfs.cli,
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
    monkeypatch.setattr(vfs.cli, "kernel_from_url", _mock_rebuild_router(monkeypatch, sqlite_url, warn_report))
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
    monkeypatch.setattr(vfs.cli, "kernel_from_url", _mock_rebuild_router(monkeypatch, sqlite_url, fail_report))
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", sqlite_url], stdout=out, stderr=err) == 1
    assert "lease held" in err.getvalue()


# ---------------------------------------------------------------------------
# Internal CLI edge helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("code", "expected"), [(None, EX_OK), ("fatal", 1)], ids=["none", "string"])
def test_exit_code_normalizes_system_exit(code: Any, expected: int) -> None:
    """``_exit_code`` maps ``None`` to ``EX_OK`` and non-int exit payloads to 1."""
    assert vfs.cli._exit_code(SystemExit(code)) == expected


def test_cli_parser_ignores_empty_print_message() -> None:
    """``_CliParser._print_message`` is a no-op for empty strings."""
    out, err = io.StringIO(), io.StringIO()
    parser = vfs.cli._CliParser(stdout_stream=out, stderr_stream=err)
    parser._print_message("")
    assert out.getvalue() == "" and err.getvalue() == ""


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
    fs = vfs.cli.kernel_from_url(sqlite_url)

    class _FakeMcp:
        async def serve(self, *_a: Any, **_kw: Any) -> None:
            return None

    await vfs.cli._run_serve_async(_FakeMcp(), fs, {})
    assert signal.SIGTERM is not None


def test_write_run_output_renders_errors_when_stderr_empty() -> None:
    """``_write_run_output`` renders structured errors to stderr when a failed ``Run`` has empty stderr."""
    out, err = io.StringIO(), io.StringIO()
    vfs.cli._write_run_output(
        Run(ops=("cli",), exit_code=124, errors=[classified(ErrorKind.timeout, detail="deadline")]),
        stdout=out,
        stderr=err,
    )
    assert "deadline" in err.getvalue()
