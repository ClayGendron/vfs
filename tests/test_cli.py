"""Tests for the ``vfs`` CLI (``serve``, ``sh``, ``rebuild``) and ``python -m vfs.mcp``."""

from __future__ import annotations

import asyncio
import importlib
import io
import signal
import subprocess
import sys
import warnings
from typing import TYPE_CHECKING, Any

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

if TYPE_CHECKING:
    from pathlib import Path as FsPath

    import pytest

import vfs.cli
import vfs.mcp
from tests.support.tokens import other_private_key, private_key, public_pem
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.cli import EX_CONFIG, EX_OK, EX_USAGE, MAX_KEY_FILE_BYTES, _main_serve, _run, main
from vfs.mcp import HttpTransport, PyJWTVerifier, StdioTransport
from vfs.models import EntryRow
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Maintenance, RenderingReport, Rows, Run
from vfs.storage.backends import SQLiteStorage


class _TtyStringIO(io.StringIO):
    """Stream stub reporting ``isatty() == True`` for interactive REPL tests."""

    def isatty(self) -> bool:
        return True


def test_serve_refuses_system_and_open_mount_before_transport(
    tmp_path: FsPath,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``--as system`` exits 64 before storage; open mounts exit 78 before transport; ``--allow-open`` proceeds."""
    db_file = tmp_path / "open.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    router_calls = 0
    real_router = vfs.cli.router_from_url

    def spy_router(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        nonlocal router_calls
        router_calls += 1
        return real_router(*args, **kwargs)

    monkeypatch.setattr(vfs.cli, "router_from_url", spy_router)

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

    monkeypatch.setattr(vfs.mcp, "serve", spy_serve)
    monkeypatch.setattr(serve_mod, "_serve_stdio", spy_stdio_run)

    # 1. --as system exits 64 with 0 stdout bytes and 0 storage/serve calls.
    out, err = io.StringIO(), io.StringIO()
    code = _run(["serve", "--url", db_url, "--transport", "stdio", "--as", "system"], stdout=out, stderr=err)
    assert code == EX_USAGE
    assert out.getvalue() == ""
    assert "system" in err.getvalue().lower()
    assert router_calls == 0
    assert serve_calls == []
    assert transport_starts == 0

    # 2. Default-open SQLite DB (and nested /contrib contribute posture) exits 78 without starting transport.
    async def _seed_nested() -> None:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(db_file), posture="read_write"))
        try:
            res = await fs.set_posture("/contrib", "contribute", authority=Authority.system())
            assert res.success is True
        finally:
            await fs.close()

    asyncio.run(_seed_nested())

    out, err = io.StringIO(), io.StringIO()
    code = _run(["serve", "--url", db_url, "--transport", "stdio", "--as", "alice"], stdout=out, stderr=err)
    assert code == EX_CONFIG
    assert out.getvalue() == ""
    assert "/" in err.getvalue() and "/contrib" in err.getvalue()
    assert transport_starts == 0

    # 3. With --allow-open, serve() receives allow_open=True and alice authority, and closes fs cleanly.
    captured: list[tuple[AsyncVirtualFileSystem, dict[str, Any]]] = []
    closed_flags: list[bool] = []

    async def fake_serve_ok(fs: AsyncVirtualFileSystem, **kwargs: Any) -> None:
        captured.append((fs, kwargs))

    def spy_router_track_close(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        fs = real_router(*args, **kwargs)
        orig_close = fs.close

        async def _tracked_close() -> None:
            closed_flags.append(True)
            await orig_close()

        monkeypatch.setattr(fs, "close", _tracked_close)
        return fs

    monkeypatch.setattr(vfs.cli, "router_from_url", spy_router_track_close)
    monkeypatch.setattr(vfs.mcp, "serve", fake_serve_ok)

    out, err = io.StringIO(), io.StringIO()
    code = _run(
        ["serve", "--url", db_url, "--transport", "stdio", "--as", "alice", "--allow-open"],
        stdout=out,
        stderr=err,
    )
    assert code == EX_OK
    assert out.getvalue() == "" and err.getvalue() == ""
    assert len(captured) == 1
    cfg = captured[0][1]["transport"]
    assert isinstance(cfg, StdioTransport)
    assert cfg.allow_open is True
    assert cfg.authority == Authority.of(Principal("alice", kind="user"))
    assert closed_flags == [True]

    # 4. KeyboardInterrupt, SIGTERM cancel, RuntimeError, and router error all exit cleanly and close fs.
    async def fake_serve_kb(_fs: AsyncVirtualFileSystem, **_kwargs: Any) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve_kb)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", db_url, "--as", "anon", "--allow-open"], stdout=out, stderr=err) == EX_OK
    assert len(closed_flags) == 2

    async def fake_serve_cancel(_fs: AsyncVirtualFileSystem, **_kwargs: Any) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve_cancel)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", db_url, "--as", "anon", "--allow-open"], stdout=out, stderr=err) == EX_OK
    assert len(closed_flags) == 3

    async def fake_serve_runtime(_fs: AsyncVirtualFileSystem, **_kwargs: Any) -> None:
        raise RuntimeError("inspection failed")

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve_runtime)
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", db_url, "--as", "anon", "--allow-open"], stdout=out, stderr=err) == 1
    assert "inspection failed" in err.getvalue()
    assert len(closed_flags) == 4

    # Router failure (sync driver) exits EX_CONFIG with zero stdout.
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", "sqlite:///sync.db", "--as", "alice"], stdout=out, stderr=err) == EX_CONFIG
    assert out.getvalue() == "" and "sqlite+aiosqlite" in err.getvalue()


def test_serve_http_flags_key_files_and_python_m_delegation(
    tmp_path: FsPath,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP flags, key rotation, leeway, env fallbacks, flag conflicts, --actor, and python -m vfs.mcp parity."""
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'http.db'}"
    pem1 = public_pem(private_key())
    pem2 = public_pem(other_private_key())
    k1 = tmp_path / "k1.pem"
    k2 = tmp_path / "k2.pem"
    k1.write_bytes(pem1)
    k2.write_bytes(pem2)
    bad_key = tmp_path / "bad.pem"
    bad_key.write_bytes(b"SECRET_NOT_A_PEM_BYTES_12345")
    huge_key = tmp_path / "huge.pem"
    huge_key.write_bytes(b"X" * (MAX_KEY_FILE_BYTES + 1))

    captured: list[dict[str, Any]] = []

    async def fake_serve(_fs: AsyncVirtualFileSystem, **kwargs: Any) -> None:
        captured.append(kwargs)

    monkeypatch.setattr(vfs.mcp, "serve", fake_serve)

    # 1. Single bare key, zero leeway, explicit HTTP flags.
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            db_url,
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
            str(k1),
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_OK and out.getvalue() == "" and err.getvalue() == ""
    cfg1 = captured[-1]["transport"]
    assert isinstance(cfg1, HttpTransport)
    assert cfg1.host == "0.0.0.0"
    assert cfg1.port == 9000
    assert cfg1.tools == frozenset({"read", "ls"})
    assert cfg1.allow_anonymous is True
    assert isinstance(cfg1.token_verifier, PyJWTVerifier)

    # 2. Repeated bare keys + leeway + env fallbacks (VFS_URL, VFS_JWT_*).
    monkeypatch.setenv("VFS_URL", db_url)
    monkeypatch.setenv("VFS_SCHEMA", "app")
    monkeypatch.setenv("VFS_EMBEDDER", "hash:32")
    monkeypatch.setenv("VFS_JWT_ISSUER", "https://iss.env")
    monkeypatch.setenv("VFS_JWT_AUDIENCE", "https://aud.env")
    monkeypatch.setenv("VFS_JWT_PUBLIC_KEY_FILE", str(k1))
    monkeypatch.setenv("VFS_JWT_LEEWAY", "30")
    out, err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--transport", "http"], stdout=out, stderr=err) == EX_OK
    cfg2 = captured[-1]["transport"]
    assert isinstance(cfg2, HttpTransport) and isinstance(cfg2.token_verifier, PyJWTVerifier)

    out, err = io.StringIO(), io.StringIO()
    assert (
        _run(
            ["serve", "--transport", "http", "--public-key", str(k1), "--public-key", str(k2), "--leeway", "15"],
            stdout=out,
            stderr=err,
        )
        == EX_OK
    )

    # 3. kid=path mapping mode.
    out, err = io.StringIO(), io.StringIO()
    assert (
        _run(
            [
                "serve",
                "--transport",
                "http",
                "--public-key",
                f"k1={k1}",
                "--public-key",
                f"k2={k2}",
                "--tools",
                "verbs",
            ],
            stdout=out,
            stderr=err,
        )
        == EX_OK
    )
    assert isinstance(captured[-1]["transport"], HttpTransport)
    assert captured[-1]["transport"].tools == "verbs"

    # 4. --actor on stdio produces Authority.on_behalf_of(..., actor=Principal(..., kind="service")).
    out, err = io.StringIO(), io.StringIO()
    assert (
        _run(
            [
                "serve",
                "--url",
                db_url,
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
        == EX_OK
    )
    expected_auth = Authority.on_behalf_of(
        {Principal("alice", kind="user")},
        actor=Principal("svc-bridge", kind="service"),
    )
    cfg4 = captured[-1]["transport"]
    assert isinstance(cfg4, StdioTransport)
    assert cfg4.authority == expected_auth
    assert cfg4.tools == "cli"

    # Clear env fallbacks for error-path checks.
    for env_key in (
        "VFS_URL",
        "VFS_SCHEMA",
        "VFS_EMBEDDER",
        "VFS_JWT_ISSUER",
        "VFS_JWT_AUDIENCE",
        "VFS_JWT_PUBLIC_KEY_FILE",
        "VFS_JWT_LEEWAY",
    ):
        monkeypatch.delenv(env_key, raising=False)

    # 5. Usage errors (EX_USAGE = 64).
    usage_cases = [
        ["serve"],  # missing --url
        ["serve", "--url", db_url],  # missing --as on stdio
        ["serve", "--url", db_url, "--as", "alice", "--host", "127.0.0.1"],  # HTTP flag on stdio
        ["serve", "--url", db_url, "--as", "anon", "--actor", "svc"],  # --actor with anon
        ["serve", "--url", db_url, "--as", "group:eng"],  # invalid principal
        ["serve", "--url", db_url, "--as", "alice", "--actor", "system"],  # invalid actor
        ["serve", "--url", db_url, "--as", "alice", "--tools", ""],  # blank --tools
        ["serve", "--url", db_url, "--as", "alice", "--tools", "read,,ls"],  # empty entry in --tools
        ["serve", "--url", db_url, "--as", "alice", "--tools", "cli,read"],  # cli + verb on stdio
        ["serve", "--url", db_url, "--transport", "http", "--as", "alice"],  # --as on HTTP
        ["serve", "--url", db_url, "--transport", "http", "--host", "   "],  # blank host
        ["serve", "--url", db_url, "--transport", "http", "--port", "abc"],  # bad port syntax
        ["serve", "--url", db_url, "--transport", "http", "--port", "70000"],  # out-of-range port
        ["serve", "--url", db_url, "--transport", "http"],  # missing issuer
        ["serve", "--url", db_url, "--transport", "http", "--issuer", "i"],  # missing audience
        ["serve", "--url", db_url, "--transport", "http", "--issuer", "i", "--audience", "a"],  # missing public-key
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            str(k1),
            "--public-key",
            f"k2={k2}",
        ],  # mixed bare and kid=path
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            "   ",
        ],  # blank bare key
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            "=onlypath",
        ],  # blank kid
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            f"k1={k1}",
            "--public-key",
            f"k1={k2}",
        ],  # duplicate kid
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            str(k1),
            "--leeway",
            "not-a-float",
        ],
        ["--unknown-flag"],
    ]
    for argv in usage_cases:
        out, err = io.StringIO(), io.StringIO()
        assert _run(argv, stdout=out, stderr=err) == EX_USAGE, argv
        assert out.getvalue() == "", argv
        assert err.getvalue(), argv

    # 6. Config errors (EX_CONFIG = 78): leeway bounds, >8 keys, missing/oversize/corrupt key files.
    config_cases = [
        ["--public-key", str(k1), "--leeway", "-1"],
        ["--public-key", str(k1), "--leeway", "301"],
        ["--public-key", str(k1), "--leeway", "nan"],
        *[
            ["--public-key", str(bad_key)],
            ["--public-key", f"k1={bad_key}"],
            ["--public-key", str(huge_key)],
            ["--public-key", str(tmp_path / "does-not-exist.pem")],
        ],
        [arg for i in range(9) for arg in ("--public-key", f"k{i}={k1}")],
    ]
    for extra in config_cases:
        out, err = io.StringIO(), io.StringIO()
        rc = _run(
            ["serve", "--url", db_url, "--transport", "http", "--issuer", "i", "--audience", "a", *extra],
            stdout=out,
            stderr=err,
        )
        assert rc == EX_CONFIG, extra
        assert out.getvalue() == ""
        assert "SECRET_NOT_A_PEM_BYTES_12345" not in err.getvalue()
        if str(bad_key) in " ".join(extra):
            assert str(bad_key) in err.getvalue(), err.getvalue()

    # Multi-key rotation where the second key is corrupt names the offending key file path.
    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            f"k1={k1}",
            "--public-key",
            f"k2={bad_key}",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG and out.getvalue() == ""
    assert str(bad_key) in err.getvalue() and "SECRET_NOT_A_PEM_BYTES_12345" not in err.getvalue()

    # Non-PEM PyJWTVerifier configuration rejection falls back to the generic config message.
    with monkeypatch.context() as mp:
        real_verifier = vfs.mcp.PyJWTVerifier

        def _reject_once(*, issuer: str, audience: str, **kwargs: Any) -> Any:
            if issuer == "bad-iss":
                raise ValueError("bad issuer config")
            return real_verifier(issuer=issuer, audience=audience, **kwargs)

        mp.setattr(vfs.mcp, "PyJWTVerifier", _reject_once)
        out, err = io.StringIO(), io.StringIO()
        rc = _run(
            [
                "serve",
                "--url",
                db_url,
                "--transport",
                "http",
                "--issuer",
                "bad-iss",
                "--audience",
                "a",
                "--public-key",
                str(k1),
            ],
            stdout=out,
            stderr=err,
        )
        assert rc == EX_CONFIG and "bad issuer config" in err.getvalue()

    # 7. --version, --help, main(), _main_serve() direct & python -m vfs.mcp subprocess parity.
    out, err = io.StringIO(), io.StringIO()
    assert _run(["--version"], stdout=out, stderr=err) == EX_OK
    assert out.getvalue().startswith("vfs ")
    assert main(["--version"]) == EX_OK

    out, err = io.StringIO(), io.StringIO()
    assert _main_serve(["--help"], stdout=out, stderr=err) == EX_OK
    assert "--transport" in out.getvalue()

    out, err = io.StringIO(), io.StringIO()
    assert _main_serve(["--url", db_url, "--transport", "stdio", "--as", "system"], stdout=out, stderr=err) == EX_USAGE

    proc_help = subprocess.run(
        [sys.executable, "-m", "vfs.mcp", "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc_help.returncode == EX_OK and "--transport" in proc_help.stdout

    proc_sys = subprocess.run(
        [sys.executable, "-m", "vfs.mcp", "--url", db_url, "--transport", "stdio", "--as", "system"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc_sys.returncode == EX_USAGE
    assert proc_sys.stdout == ""
    assert "system" in proc_sys.stderr.lower()


async def test_serve_end_to_end_tools_list_matches_m1(tmp_path: FsPath) -> None:
    """``python -m vfs.mcp`` over real stdio serves ``cli`` by default and 21 verbs under ``--tools verbs``."""
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'e2e.db'}"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)

        params_cli = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "vfs.mcp",
                "--url",
                db_url,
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
            stdio_client(params_cli) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
            await session.initialize()
            listed = await session.list_tools()
            assert [tool.name for tool in listed.tools] == ["cli"]

        params_verbs = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "vfs.mcp",
                "--url",
                db_url,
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
            stdio_client(params_verbs) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
            await session.initialize()
            listed_verbs = await session.list_tools()
            assert len(listed_verbs.tools) == 21
            assert "cli" not in {tool.name for tool in listed_verbs.tools}

    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


def test_sh_one_shot_repl_and_rebuild(tmp_path: FsPath, monkeypatch: pytest.MonkeyPatch) -> None:
    """``vfs sh`` (one-shot, REPL, TTY, errors) and ``vfs rebuild`` (full, --refresh, warnings, failure)."""
    db_file = tmp_path / "sh.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    async def _seed() -> None:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(db_file), posture="read_write"))
        try:
            assert (await fs.write(path="/notes/hello.md", content="hello from vfs\n", parents=True)).success is True
        finally:
            await fs.close()

    asyncio.run(_seed())

    # 1. One-shot -c and positional line forms.
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", db_url, "--cwd", "/notes", "--as", "alice", "-c", "cat hello.md"], stdout=out, stderr=err)
    assert rc == EX_OK and out.getvalue() == "hello from vfs\n" and err.getvalue() == ""

    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", db_url, "--cwd", "/notes", "cat hello.md"], stdout=out, stderr=err)
    assert rc == EX_OK and out.getvalue() == "hello from vfs\n"

    # 2. Usage / config errors on sh.
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh"], stdout=out, stderr=err) == EX_USAGE
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", db_url, "-c", "ls", "ls"], stdout=out, stderr=err) == EX_USAGE
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", db_url, "--as", "system", "-c", "ls"], stdout=out, stderr=err) == EX_USAGE
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", db_url, "--cwd", "/\x00bad", "-c", "ls"], stdout=out, stderr=err) == EX_USAGE
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", "sqlite:///sync.db", "-c", "ls"], stdout=out, stderr=err) == EX_CONFIG

    # 3. Syntax error writes rendered error text to stderr and exits non-zero; stderr from command writes to stderr.
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", db_url, "-c", "echo 'unterminated"], stdout=out, stderr=err)
    assert rc != 0 and err.getvalue() != ""

    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", db_url, "-c", "cat /does_not_exist"], stdout=out, stderr=err)
    assert rc != 0 and err.getvalue() != ""

    # 4. Piped multi-line REPL emits zero prompts on non-TTY stdin and stops on exit/EOF.
    piped_in = io.StringIO("\nls /notes\ncat /notes/hello.md\nexit\necho unreachable\n")
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["sh", "--url", db_url], stdin=piped_in, stdout=out, stderr=err)
    assert rc == EX_OK
    assert "hello.md" in out.getvalue() and "hello from vfs\n" in out.getvalue()
    assert "unreachable" not in out.getvalue()
    assert "vfs:/" not in err.getvalue()

    # Empty EOF piped REPL returns 0.
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", db_url], stdin=io.StringIO(""), stdout=out, stderr=err) == EX_OK

    # Interactive TTY REPL emits prompts and survives KeyboardInterrupt on readline and command execution.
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

    rc = _run(["sh", "--url", db_url], stdin=_InteractiveIn(), stdout=tty_out, stderr=tty_err)
    assert rc == EX_OK
    assert "vfs:/> " in tty_err.getvalue()
    assert "tty-ok\n" in tty_out.getvalue()

    # Interactive KeyboardInterrupt during fs.cli continues cleanly; non-interactive KeyboardInterrupt exits 0.
    real_router = vfs.cli.router_from_url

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

    monkeypatch.setattr(vfs.cli, "router_from_url", _kb_router)
    tty_err2, tty_out2 = _TtyStringIO(), io.StringIO()
    rc = _run(
        ["sh", "--url", db_url], stdin=_TtyStringIO("echo first\necho second\n"), stdout=tty_out2, stderr=tty_err2
    )
    assert rc == EX_OK and "second\n" in tty_out2.getvalue()

    # Non-interactive KeyboardInterrupt during fs.cli exits EX_OK via outer handler.
    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", db_url], stdin=io.StringIO("echo boom\n"), stdout=out, stderr=err) == EX_OK

    # Non-interactive KeyboardInterrupt during readline exits EX_OK.
    class _KbReadline(io.StringIO):
        def readline(self, size: int = -1) -> str:
            raise KeyboardInterrupt

    out, err = io.StringIO(), io.StringIO()
    assert _run(["sh", "--url", db_url], stdin=_KbReadline(), stdout=out, stderr=err) == EX_OK
    monkeypatch.setattr(vfs.cli, "router_from_url", real_router)

    # 5. vfs rebuild and vfs rebuild --refresh.
    out, err = io.StringIO(), io.StringIO()
    rc = _run(["rebuild", "--url", db_url, "--embedder", "hash:64"], stdout=out, stderr=err)
    assert rc == EX_OK, err.getvalue()
    assert "rebuilt" in out.getvalue()
    assert "embedded=" in out.getvalue()
    assert "model=hash/blake2b-tokens-bigrams@64" in out.getvalue()

    out, err = io.StringIO(), io.StringIO()
    rc = _run(["rebuild", "--url", db_url, "--embedder", "hash:64", "--refresh"], stdout=out, stderr=err)
    assert rc == EX_OK, err.getvalue()
    assert "refreshed" in out.getvalue()

    # Rebuild usage & config errors.
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild"], stdout=out, stderr=err) == EX_USAGE
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", "sqlite:///sync.db"], stdout=out, stderr=err) == EX_CONFIG

    # Rebuild warnings and failure paths, plus unsupported storage.
    class _NoRebuildStorage:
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

    monkeypatch.setattr(
        vfs.cli,
        "router_from_url",
        lambda *_a, **_kw: AsyncVirtualFileSystem(storage=_NoRebuildStorage()),
    )
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", db_url], stdout=out, stderr=err) == EX_CONFIG
    assert "does not support rebuild" in err.getvalue()

    def _mock_rebuild_router(report: Maintenance) -> Any:
        def _factory(*_a: Any, **_kw: Any) -> AsyncVirtualFileSystem:
            fs = real_router(db_url)
            root = fs.mounts()[0].storage

            async def _fake_rebuild(*_ra: Any, **_rkw: Any) -> Maintenance:
                return report

            monkeypatch.setattr(root, "rebuild", _fake_rebuild)
            return fs

        return _factory

    # Success with rendering report + warning error.
    warn_report = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=2),
        errors=[classified(ErrorKind.truncated, severity=Severity.warning, detail="partial")],
    )
    monkeypatch.setattr(vfs.cli, "router_from_url", _mock_rebuild_router(warn_report))
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", db_url], stdout=out, stderr=err) == EX_OK
    assert "rendered=2" in out.getvalue() and "vfs.budget_exhausted.truncated" in err.getvalue()

    # Failed rebuild exits 1 with errors on stderr.
    fail_report = Maintenance(
        ops=("rebuild",),
        errors=[classified(ErrorKind.conflict, detail="lease held")],
    )
    monkeypatch.setattr(vfs.cli, "router_from_url", _mock_rebuild_router(fail_report))
    out, err = io.StringIO(), io.StringIO()
    assert _run(["rebuild", "--url", db_url], stdout=out, stderr=err) == 1
    assert "lease held" in err.getvalue()

    # Exercise SIGTERM fallback when add_signal_handler raises NotImplementedError and non-int SystemExit helper.
    monkeypatch.setattr(vfs.cli, "router_from_url", real_router)
    assert vfs.cli._exit_code(SystemExit(None)) == EX_OK
    assert vfs.cli._exit_code(SystemExit("fatal")) == 1
    parser = vfs.cli._CliParser(stdout_stream=io.StringIO(), stderr_stream=io.StringIO())
    parser._print_message("")  # empty message no-op

    async def _exercise_sigterm_fallback() -> None:
        loop = asyncio.get_running_loop()
        monkeypatch.setattr(
            loop,
            "add_signal_handler",
            lambda *_a, **_kw: (_ for _ in ()).throw(NotImplementedError("win")),
        )
        fs = real_router(db_url)

        class _FakeMcp:
            async def serve(self, *_a: Any, **_kw: Any) -> None:
                return None

        await vfs.cli._run_serve_async(_FakeMcp(), fs, {})

    asyncio.run(_exercise_sigterm_fallback())
    assert signal.SIGTERM is not None

    # Exercise empty-stderr failed Run fallback in _write_run_output and missing vfs.mcp ImportError in _handle_serve.
    err_out, err_err = io.StringIO(), io.StringIO()
    vfs.cli._write_run_output(
        Run(ops=("cli",), exit_code=124, errors=[classified(ErrorKind.timeout, detail="deadline")]),
        stdout=err_out,
        stderr=err_err,
    )
    assert "deadline" in err_err.getvalue()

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
    imp_out, imp_err = io.StringIO(), io.StringIO()
    assert _run(["serve", "--url", db_url, "--as", "alice"], stdout=imp_out, stderr=imp_err) == EX_CONFIG
    assert imp_out.getvalue() == "" and "vfs-py[mcp]" in imp_err.getvalue()


def test_mcp_main_module_imports_main_serve() -> None:
    """Importing ``vfs.mcp.__main__`` wires its entry point directly to ``vfs.cli._main_serve``."""
    main_mod = importlib.import_module("vfs.mcp.__main__")
    assert main_mod._main_serve is _main_serve


def test_serve_over_limit_leeway_and_keys_report_verifier_message(tmp_path: FsPath) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'leeway.db'}"
    k1 = tmp_path / "k1.pem"
    k1.write_bytes(public_pem(private_key()))

    out, err = io.StringIO(), io.StringIO()
    rc = _run(
        [
            "serve",
            "--url",
            db_url,
            "--transport",
            "http",
            "--issuer",
            "i",
            "--audience",
            "a",
            "--public-key",
            str(k1),
            "--leeway",
            "301",
        ],
        stdout=out,
        stderr=err,
    )
    assert rc == EX_CONFIG
    assert "a token verifier needs a finite leeway between 0 and 300 seconds" in err.getvalue()

    out2, err2 = io.StringIO(), io.StringIO()
    nine_keys = [arg for i in range(9) for arg in ("--public-key", f"k{i}={k1}")]
    rc2 = _run(
        ["serve", "--url", db_url, "--transport", "http", "--issuer", "i", "--audience", "a", *nine_keys],
        stdout=out2,
        stderr=err2,
    )
    assert rc2 == EX_CONFIG
    assert "a token verifier needs between 1 and 8 public_keys" in err2.getvalue()
