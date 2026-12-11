"""Command-line entry point for ``vfs serve``, ``vfs sh``, and ``vfs rebuild``.

The core install owns ``vfs --help``, ``vfs --version``, ``vfs sh``, and
``vfs rebuild`` without importing ``vfs.mcp``, ``mcp``, ``mcp_types``,
``pyjwt``, ``starlette``, or ``uvicorn``. Only ``vfs serve`` (and
``python -m vfs.mcp``) lazily loads ``vfs.mcp`` via ``importlib.import_module``.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import os
import signal
import sys
from importlib.metadata import version as _pkg_version
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Any, Final, NamedTuple, NoReturn, TextIO

from vfs.authority import ANONYMOUS_NAME, SYSTEM_NAME, Authority, Principal, _principal_id
from vfs.ops import RUNGS
from vfs.paths import resolve_path
from vfs.results.render import render_errors
from vfs.storage.backends import DatabaseStorage
from vfs.storage.grants import GRANT_LEVELS, Posture
from vfs.storage.protocol import SupportsRebuild
from vfs.url import kernel_from_url

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.base import AsyncVirtualFileSystem

EX_OK: Final[int] = 0
"""Successful termination."""

EX_USAGE: Final[int] = 64
"""Command-line usage error (BSD ``sysexits.h`` ``EX_USAGE``)."""

EX_CONFIG: Final[int] = 78
"""Configuration error: refused open mount, missing extra, bad URL/embedder/key (BSD ``EX_CONFIG``)."""

MAX_KEY_FILE_BYTES: Final[int] = 64 * 1024
"""Maximum size in bytes read from a single JWT public key file (64 KiB)."""


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``vfs`` console script."""
    return _run(argv)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_POSTURE_CHOICES: Final[tuple[str, ...]] = RUNGS


class _StorageArgs(NamedTuple):
    url: str | None
    schema: str | None
    embedder: str | None
    posture: Posture


class _KeyEntries(NamedTuple):
    spec: list[str] | dict[str, str]
    is_mapping: bool


class _StdioServeArgs(NamedTuple):
    authority: Authority
    tools: str | frozenset[str] | None
    allow_open: bool


class _HttpServeArgs(NamedTuple):
    host: str
    port: int
    issuer: str
    audience: str
    keys: _KeyEntries
    leeway: float
    tools: str | frozenset[str] | None
    allow_open: bool
    allow_anonymous: bool


class _CliParser(argparse.ArgumentParser):
    """``ArgumentParser`` writing exclusively to injected streams and exiting ``EX_USAGE`` on errors."""

    def __init__(
        self,
        *args: Any,
        stdout_stream: TextIO | None = None,
        stderr_stream: TextIO | None = None,
        **kwargs: Any,
    ) -> None:
        self._stdout_stream: TextIO = stdout_stream if stdout_stream is not None else sys.stdout
        self._stderr_stream: TextIO = stderr_stream if stderr_stream is not None else sys.stderr
        super().__init__(*args, **kwargs)

    def _print_message(self, message: str, file: Any = None) -> None:
        if not message:
            return
        target = self._stderr_stream if file is sys.stderr else self._stdout_stream
        target.write(message)

    def error(self, message: str) -> NoReturn:
        self._stderr_stream.write(f"{self.prog}: {message}\n")
        raise SystemExit(EX_USAGE)


def _add_storage_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--url", default=None, help="Database URL (fallback: VFS_URL)")
    parser.add_argument("--schema", default=None, help="Database schema name (fallback: VFS_SCHEMA)")
    parser.add_argument(
        "--embedder",
        default=None,
        help="Embedder spec: hash[:dim], model2vec[:model], openai:<model>[@dim] (fallback: VFS_EMBEDDER)",
    )
    parser.add_argument(
        "--posture",
        choices=_POSTURE_CHOICES,
        default="read_write",
        help="Default root posture when provisioning a new database (default: read_write)",
    )


def _add_serve_options(parser: argparse.ArgumentParser) -> None:
    _add_storage_options(parser)
    parser.add_argument(
        "--transport", choices=("stdio", "http"), default="stdio", help="MCP transport (default: stdio)"
    )
    parser.add_argument("--as", dest="as_principal", default=None, help="Stdio caller principal ('anon' or user id)")
    parser.add_argument("--actor", default=None, help="Stdio service actor id (requires named --as)")
    parser.add_argument("--host", default=None, help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", default=None, help="HTTP bind port 0..65535 (default: 8000)")
    parser.add_argument("--tools", default=None, help="Tool surface: 'cli', 'verbs', or comma-separated tool names")
    parser.add_argument(
        "--allow-open", action="store_true", default=False, help="Allow serving anonymously writable mounts"
    )
    parser.add_argument(
        "--allow-anonymous", action="store_true", default=False, help="HTTP only: allow unauthenticated requests"
    )
    parser.add_argument("--issuer", default=None, help="HTTP JWT issuer (fallback: VFS_JWT_ISSUER)")
    parser.add_argument("--audience", default=None, help="HTTP JWT audience (fallback: VFS_JWT_AUDIENCE)")
    parser.add_argument(
        "--public-key",
        dest="public_keys",
        action="append",
        default=None,
        help="HTTP JWT PEM file path or kid=path (repeatable; fallback: VFS_JWT_PUBLIC_KEY_FILE)",
    )
    parser.add_argument(
        "--leeway", default=None, help="HTTP JWT clock skew leeway seconds 0..300 (fallback: VFS_JWT_LEEWAY)"
    )


def _build_main_parser(*, prog: str, stdout: TextIO, stderr: TextIO) -> _CliParser:
    parser = _CliParser(prog=prog, stdout_stream=stdout, stderr_stream=stderr)
    parser.add_argument("--version", action="version", version=f"vfs {_pkg_version('vfs-py')}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_p = subparsers.add_parser(
        "serve",
        help="Serve a vfs store over MCP (stdio or Streamable HTTP)",
        stdout_stream=stdout,
        stderr_stream=stderr,
    )
    _add_serve_options(serve_p)

    sh_p = subparsers.add_parser(
        "sh",
        help="Run one shell line or an interactive REPL against a vfs store",
        stdout_stream=stdout,
        stderr_stream=stderr,
    )
    _add_storage_options(sh_p)
    sh_p.add_argument("--as", dest="as_principal", default=None, help="Caller principal (default: anon)")
    sh_p.add_argument("--cwd", default="/", help="Starting working directory (default: /)")
    sh_p.add_argument("-c", dest="shell_command", default=None, help="Execute one shell line and exit")
    sh_p.add_argument("line", nargs="?", default=None, help="Optional shell line to execute")

    rebuild_p = subparsers.add_parser(
        "rebuild",
        help="Rebuild or incrementally refresh the search index of a vfs store",
        stdout_stream=stdout,
        stderr_stream=stderr,
    )
    _add_storage_options(rebuild_p)
    rebuild_p.add_argument(
        "--refresh", action="store_true", default=False, help="Run incremental refresh instead of full rebuild"
    )

    return parser


def _build_serve_parser(*, prog: str, stdout: TextIO, stderr: TextIO) -> _CliParser:
    parser = _CliParser(prog=prog, stdout_stream=stdout, stderr_stream=stderr)
    _add_serve_options(parser)
    return parser


def _err(stderr: TextIO, prog: str, message: str, code: int) -> int:
    stderr.write(f"{prog}: {message}\n")
    return code


def _resolve_storage_args(args: argparse.Namespace) -> _StorageArgs:
    url = args.url if args.url is not None else os.environ.get("VFS_URL")
    if url is not None:
        url = url.strip() or None
    schema = args.schema if args.schema is not None else os.environ.get("VFS_SCHEMA")
    if schema is not None:
        schema = schema.strip() or None
    embedder = args.embedder if args.embedder is not None else os.environ.get("VFS_EMBEDDER")
    if embedder is not None:
        embedder = embedder.strip() or None
    posture: Posture = args.posture
    assert posture in GRANT_LEVELS
    return _StorageArgs(url=url, schema=schema, embedder=embedder, posture=posture)


def _parse_tools_spec(raw: str | None, *, transport: str) -> str | frozenset[str] | None:
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        msg = "--tools must not be empty"
        raise ValueError(msg)
    if stripped in {"cli", "verbs"}:
        return stripped
    parts = [part.strip() for part in stripped.split(",")]
    if any(not part for part in parts):
        msg = "--tools must not contain empty tool names"
        raise ValueError(msg)
    selected = frozenset(parts)
    if transport == "stdio" and "cli" in selected and len(selected) > 1:
        msg = "on stdio, --tools cannot combine 'cli' with other tools"
        raise ValueError(msg)
    return selected


def _parse_principal_authority(as_principal: str, *, actor: str | None = None) -> Authority:
    name = as_principal.strip()
    if name == SYSTEM_NAME:
        msg = f"--as {SYSTEM_NAME!r} is refused: CLI commands never run as system"
        raise ValueError(msg)
    if name == ANONYMOUS_NAME:
        if actor is not None:
            msg = "--actor requires a named non-anonymous --as principal"
            raise ValueError(msg)
        return Authority.anonymous()
    validated = _principal_id(as_principal)
    if validated is None:
        msg = f"invalid --as principal {as_principal!r}"
        raise ValueError(msg)
    user = Principal(validated, kind="user")
    if actor is not None:
        validated_actor = _principal_id(actor)
        if validated_actor is None:
            msg = f"invalid --actor service id {actor!r}"
            raise ValueError(msg)
        return Authority.on_behalf_of({user}, actor=Principal(validated_actor, kind="service"))
    return Authority.of(user)


def _parse_key_entries(raw_entries: Sequence[str]) -> _KeyEntries:
    """Validate ``--public-key`` entry syntax before touching the filesystem."""
    has_equals = ["=" in entry for entry in raw_entries]
    if any(has_equals) and not all(has_equals):
        msg = "cannot mix bare --public-key paths with kid=path entries"
        raise ValueError(msg)
    if not all(has_equals):
        paths: list[str] = []
        for entry in raw_entries:
            path = entry.strip()
            if not path:
                msg = "--public-key path must not be blank"
                raise ValueError(msg)
            paths.append(path)
        return _KeyEntries(spec=paths, is_mapping=False)
    mapping: dict[str, str] = {}
    for entry in raw_entries:
        kid, _, path = entry.partition("=")
        kid_clean = kid.strip()
        path_clean = path.strip()
        if not kid_clean or not path_clean:
            msg = "--public-key kid=path entry must have nonblank kid and path"
            raise ValueError(msg)
        if kid_clean in mapping:
            msg = f"duplicate --public-key kid {kid_clean!r}"
            raise ValueError(msg)
        mapping[kid_clean] = path_clean
    return _KeyEntries(spec=mapping, is_mapping=True)


def _parse_stdio_serve_args(args: argparse.Namespace, tools: str | frozenset[str] | None) -> _StdioServeArgs:
    http_flags = [
        flag
        for flag, present in (
            ("--host", args.host is not None),
            ("--port", args.port is not None),
            ("--allow-anonymous", bool(args.allow_anonymous)),
            ("--issuer", args.issuer is not None),
            ("--audience", args.audience is not None),
            ("--public-key", args.public_keys is not None),
            ("--leeway", args.leeway is not None),
        )
        if present
    ]
    if http_flags:
        msg = f"{', '.join(http_flags)} may only be used with --transport http"
        raise ValueError(msg)
    if args.as_principal is None:
        msg = "--as is required with --transport stdio"
        raise ValueError(msg)
    authority = _parse_principal_authority(args.as_principal, actor=args.actor)
    return _StdioServeArgs(authority=authority, tools=tools, allow_open=bool(args.allow_open))


def _parse_http_serve_args(args: argparse.Namespace, tools: str | frozenset[str] | None) -> _HttpServeArgs:
    if args.as_principal is not None or args.actor is not None:
        msg = "--as and --actor may only be used with --transport stdio"
        raise ValueError(msg)
    host = args.host if args.host is not None else "127.0.0.1"
    if not host.strip():
        msg = "--host must not be blank"
        raise ValueError(msg)
    port = 8000
    if args.port is not None:
        try:
            port = int(args.port)
        except ValueError:
            msg = f"invalid --port {args.port!r}: expected integer 0..65535"
            raise ValueError(msg) from None
        if port < 0 or port > 65535:
            msg = f"invalid --port {port}: expected integer 0..65535"
            raise ValueError(msg)
    raw_issuer = args.issuer if args.issuer is not None else os.environ.get("VFS_JWT_ISSUER")
    if not raw_issuer or not raw_issuer.strip():
        msg = "--issuer (or VFS_JWT_ISSUER) is required with --transport http"
        raise ValueError(msg)
    raw_audience = args.audience if args.audience is not None else os.environ.get("VFS_JWT_AUDIENCE")
    if not raw_audience or not raw_audience.strip():
        msg = "--audience (or VFS_JWT_AUDIENCE) is required with --transport http"
        raise ValueError(msg)
    raw_keys = args.public_keys
    if not raw_keys:
        env_key = os.environ.get("VFS_JWT_PUBLIC_KEY_FILE")
        raw_keys = [env_key] if env_key else []
    if not raw_keys:
        msg = "--public-key (or VFS_JWT_PUBLIC_KEY_FILE) is required with --transport http"
        raise ValueError(msg)
    keys = _parse_key_entries(raw_keys)
    raw_leeway = args.leeway if args.leeway is not None else os.environ.get("VFS_JWT_LEEWAY", "0")
    try:
        leeway = float(raw_leeway)
    except ValueError:
        msg = f"invalid --leeway {raw_leeway!r}: expected a number"
        raise ValueError(msg) from None
    return _HttpServeArgs(
        host=host,
        port=port,
        issuer=raw_issuer.strip(),
        audience=raw_audience.strip(),
        keys=keys,
        leeway=leeway,
        tools=tools,
        allow_open=bool(args.allow_open),
        allow_anonymous=bool(args.allow_anonymous),
    )


def _read_key_file(path_str: str) -> bytes:
    path = FsPath(path_str)
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_KEY_FILE_BYTES + 1)
    except OSError as exc:
        msg = f"cannot read public key file {path_str!r}: {exc.strerror or exc}"
        raise ValueError(msg) from None
    if len(data) > MAX_KEY_FILE_BYTES:
        msg = f"public key file {path_str!r} exceeds {MAX_KEY_FILE_BYTES} bytes"
        raise ValueError(msg)
    return data


def _build_http_verifier(vfs_mcp: Any, http_args: _HttpServeArgs) -> Any:
    key_spec = http_args.keys.spec
    if http_args.keys.is_mapping:
        assert isinstance(key_spec, dict)
        pems_map = {kid: _read_key_file(path) for kid, path in key_spec.items()}
        key_entries = [(key_spec[kid], pem) for kid, pem in pems_map.items()]
        verifier_kwargs: dict[str, Any] = {"public_keys": pems_map, "leeway": http_args.leeway}
    else:
        assert isinstance(key_spec, list)
        pems_list = [_read_key_file(path) for path in key_spec]
        key_entries = list(zip(key_spec, pems_list, strict=True))
        if len(pems_list) == 1 and http_args.leeway == 0:
            verifier_kwargs = {"public_key": pems_list[0]}
        else:
            verifier_kwargs = {"public_keys": pems_list, "leeway": http_args.leeway}

    try:
        return vfs_mcp.PyJWTVerifier(issuer=http_args.issuer, audience=http_args.audience, **verifier_kwargs)
    except (TypeError, ValueError) as exc:
        for path_str, pem in key_entries:
            try:
                vfs_mcp.PyJWTVerifier(issuer="vfs", audience="vfs", public_key=pem)
            except (TypeError, ValueError):
                msg = f"invalid RSA public key PEM in {path_str!r}"
                raise ValueError(msg) from None
        raise ValueError(str(exc)) from None


async def _run_serve_async(vfs_mcp: Any, fs: Any, transport_config: Any) -> None:
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    sigterm_installed = False
    if task is not None:
        try:
            loop.add_signal_handler(signal.SIGTERM, task.cancel)
            sigterm_installed = True
        except (NotImplementedError, RuntimeError, ValueError):
            sigterm_installed = False
    try:
        if (refused := await _open_database(fs)) is not None:
            raise ValueError(refused)
        await vfs_mcp.serve(fs, transport=transport_config)
    except asyncio.CancelledError:
        return
    finally:
        if sigterm_installed:
            loop.remove_signal_handler(signal.SIGTERM)
        await fs.close()


def _handle_serve(args: argparse.Namespace, *, prog: str, stderr: TextIO) -> int:
    storage = _resolve_storage_args(args)
    if not storage.url:
        return _err(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)

    transport: str = args.transport
    try:
        tools = _parse_tools_spec(args.tools, transport=transport)
        parsed_serve: _StdioServeArgs | _HttpServeArgs = (
            _parse_stdio_serve_args(args, tools) if transport == "stdio" else _parse_http_serve_args(args, tools)
        )
    except ValueError as exc:
        return _err(stderr, prog, str(exc), EX_USAGE)

    try:
        vfs_mcp = importlib.import_module("vfs.mcp")
    except ImportError as exc:
        detail = str(exc) if "vfs-py[mcp]" in str(exc) else f"{exc} (install vfs-py[mcp])"
        return _err(stderr, prog, detail, EX_CONFIG)

    try:
        if isinstance(parsed_serve, _StdioServeArgs):
            transport_config: Any = vfs_mcp.StdioTransport(
                authority=parsed_serve.authority,
                tools=parsed_serve.tools,
                allow_open=parsed_serve.allow_open,
            )
        else:
            token_verifier = _build_http_verifier(vfs_mcp, parsed_serve)
            transport_config = vfs_mcp.HttpTransport(
                token_verifier=token_verifier,
                host=parsed_serve.host,
                port=parsed_serve.port,
                tools=parsed_serve.tools,
                allow_open=parsed_serve.allow_open,
                allow_anonymous=parsed_serve.allow_anonymous,
            )
    except ValueError as exc:
        return _err(stderr, prog, str(exc), EX_CONFIG)

    try:
        fs = kernel_from_url(storage.url, schema=storage.schema, embedder=storage.embedder, posture=storage.posture)
    except (ImportError, TypeError, ValueError) as exc:
        return _err(stderr, prog, str(exc), EX_CONFIG)

    try:
        asyncio.run(_run_serve_async(vfs_mcp, fs, transport_config))
    except ValueError as exc:
        return _err(stderr, prog, str(exc), EX_CONFIG)
    except RuntimeError as exc:
        return _err(stderr, prog, str(exc), 1)
    except KeyboardInterrupt:
        return EX_OK
    return EX_OK


def _write_run_output(run: Any, *, stdout: TextIO, stderr: TextIO) -> None:
    if run.stdout:
        stdout.write(run.stdout)
        stdout.flush()
    if run.stderr:
        stderr.write(run.stderr)
        stderr.flush()
    elif not run.success and run.errors:
        rendered = render_errors(run.errors)
        if rendered:
            stderr.write(f"{rendered}\n")
            stderr.flush()


async def _run_sh_async(
    fs: Any,
    *,
    prog: str,
    line: str | None,
    cwd: str,
    authority: Authority,
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    try:
        if (refused := await _open_database(fs)) is not None:
            return _err(stderr, prog, refused, EX_CONFIG)
        if line is not None:
            run = await fs.cli(line, cwd=cwd, authority=authority)
            _write_run_output(run, stdout=stdout, stderr=stderr)
            return int(run.exit_code)

        interactive = bool(stdin.isatty() and stderr.isatty())
        last_code = EX_OK
        while True:
            if interactive:
                stderr.write(f"vfs:{cwd}> ")
                stderr.flush()
            try:
                raw_line = stdin.readline()
            except KeyboardInterrupt:
                if interactive:
                    stderr.write("\n")
                    continue
                return last_code
            if raw_line == "":
                break
            stripped = raw_line.strip()
            if not stripped:
                continue
            if stripped in {"exit", "quit"}:
                break
            try:
                run = await fs.cli(stripped, cwd=cwd, authority=authority)
            except KeyboardInterrupt:
                if interactive:
                    stderr.write("\n")
                    continue
                raise
            _write_run_output(run, stdout=stdout, stderr=stderr)
            last_code = int(run.exit_code)
        return last_code
    finally:
        await fs.close()


def _handle_sh(args: argparse.Namespace, *, prog: str, stdin: TextIO, stdout: TextIO, stderr: TextIO) -> int:
    storage = _resolve_storage_args(args)
    if not storage.url:
        return _err(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)
    if args.shell_command is not None and args.line is not None:
        return _err(stderr, prog, "pass either -c LINE or a positional line, not both", EX_USAGE)

    if args.as_principal is None:
        authority = Authority.anonymous()
    else:
        try:
            authority = _parse_principal_authority(args.as_principal)
        except ValueError as exc:
            return _err(stderr, prog, str(exc), EX_USAGE)

    resolved = resolve_path(args.cwd, mutation=False)
    if resolved.path is None:
        return _err(stderr, prog, f"invalid --cwd {args.cwd!r}: {resolved.error}", EX_USAGE)

    try:
        fs = kernel_from_url(storage.url, schema=storage.schema, embedder=storage.embedder, posture=storage.posture)
    except (ImportError, TypeError, ValueError) as exc:
        return _err(stderr, prog, str(exc), EX_CONFIG)

    line = args.shell_command if args.shell_command is not None else args.line
    try:
        return asyncio.run(
            _run_sh_async(
                fs,
                prog=prog,
                line=line,
                cwd=str(resolved.path),
                authority=authority,
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
            )
        )
    except KeyboardInterrupt:
        return EX_OK


async def _run_rebuild_async(fs: Any, *, refresh: bool, prog: str, stdout: TextIO, stderr: TextIO) -> int:
    try:
        if (refused := await _open_database(fs)) is not None:
            return _err(stderr, prog, refused, EX_CONFIG)
        root_storage = fs.mounts()[0].storage
        if not isinstance(root_storage, SupportsRebuild):
            return _err(stderr, prog, "root storage backend does not support rebuild", EX_CONFIG)
        report = await root_storage.refresh() if refresh else await root_storage.rebuild()
        if report.success:
            parts = ["refreshed" if refresh else "rebuilt"]
            if report.rendering is not None:
                parts.append(f"rendered={report.rendering.rendered}")
            if report.embedding is not None:
                parts.append(f"embedded={report.embedding.embedded} model={report.embedding.model}")
            stdout.write(" ".join(parts) + "\n")
            for err in report.errors:
                stderr.write(f"{err.kind}: {err.message}\n")
            return EX_OK
        for err in report.errors:
            stderr.write(f"{err.kind}: {err.message}\n")
        return 1
    finally:
        await fs.close()


def _handle_rebuild(args: argparse.Namespace, *, prog: str, stdout: TextIO, stderr: TextIO) -> int:
    storage = _resolve_storage_args(args)
    if not storage.url:
        return _err(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)
    try:
        fs = kernel_from_url(storage.url, schema=storage.schema, embedder=storage.embedder, posture=storage.posture)
    except (ImportError, TypeError, ValueError) as exc:
        return _err(stderr, prog, str(exc), EX_CONFIG)
    return asyncio.run(_run_rebuild_async(fs, refresh=bool(args.refresh), prog=prog, stdout=stdout, stderr=stderr))


async def _open_database(fs: AsyncVirtualFileSystem) -> str | None:
    """Open each database mount once, as a command starts, and say why one refuses; ``None`` when all serve.

    The work is the first touch the first verb would do, so no later call pays for it again, and the
    connection goes back to the engine's pool. The reason is one line, with the URL's password masked.
    """
    for mount in fs.mounts():
        storage = mount.storage
        if not isinstance(storage, DatabaseStorage):
            continue
        try:
            outcome = await storage.first_touch()
        except (TypeError, ValueError) as exc:
            # A driver refuses an option it does not know, or a value of the wrong shape, by raising.
            detail = str(exc)
        else:
            if outcome.success:
                continue
            detail = "; ".join(error.message for error in outcome.errors)
        return f"cannot open the database: {_masked(detail, storage.engine.url.password)}"
    return None


def _masked(text: str, secret: str | None) -> str:
    """*text* on one line, with every occurrence of *secret* replaced by ``***``."""
    line = " ".join(text.split())
    return line.replace(secret, "***") if secret else line


def _exit_code(exc: SystemExit) -> int:
    if exc.code is None:
        return EX_OK
    if isinstance(exc.code, int):
        return exc.code
    return 1


def _run(
    argv: Sequence[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    prog: str = "vfs",
) -> int:
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    err_stream = stderr if stderr is not None else sys.stderr
    parser = _build_main_parser(prog=prog, stdout=out_stream, stderr=err_stream)
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return _exit_code(exc)

    if args.command == "serve":
        return _handle_serve(args, prog=f"{prog} serve", stderr=err_stream)
    if args.command == "sh":
        return _handle_sh(args, prog=f"{prog} sh", stdin=in_stream, stdout=out_stream, stderr=err_stream)
    return _handle_rebuild(args, prog=f"{prog} rebuild", stdout=out_stream, stderr=err_stream)


def _main_serve(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    prog: str = "python -m vfs.mcp",
) -> int:
    out_stream = stdout if stdout is not None else sys.stdout
    err_stream = stderr if stderr is not None else sys.stderr
    parser = _build_serve_parser(prog=prog, stdout=out_stream, stderr=err_stream)
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return _exit_code(exc)
    return _handle_serve(args, prog=prog, stderr=err_stream)
