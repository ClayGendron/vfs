"""The serve command: ``vfs serve`` and ``python -m vfs.mcp`` read their options here and run the MCP server.

:func:`serve_parser` holds the options, :func:`run` turns parsed options into a
transport and serves the store until the server stops, and :func:`main` is
``python -m vfs.mcp``. The ``vfs`` command in :mod:`vfs.cli` names ``serve``
without importing this module, and loads it only when ``serve`` is the command
chosen, so the core install never imports the MCP stack::

    parser = serve_parser(prog="vfs serve", stdout=sys.stdout, stderr=sys.stderr)
    args, extras = parser.parse_known_args(argv)
    code = run(args, prog="vfs serve", stderr=sys.stderr)

A usage error exits ``EX_USAGE`` and a refused setting, key file or store exits
``EX_CONFIG``, each with one line on stderr.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Final, NamedTuple, TextIO

from vfs.command_line import (
    EX_CONFIG,
    EX_OK,
    EX_USAGE,
    CommandParser,
    add_storage_options,
    exit_code,
    open_database,
    open_kernel,
    parse_principal_authority,
    report_error,
    resolve_storage_args,
)
from vfs.mcp.auth import PyJWTVerifier
from vfs.mcp.serve import HttpTransport, StdioTransport, serve

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence

    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem

MAX_KEY_FILE_BYTES: Final[int] = 64 * 1024
"""Maximum size in bytes read from a single JWT public key file (64 KiB)."""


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


# ---------------------------------------------------------------------------
# The serve command
# ---------------------------------------------------------------------------


def serve_parser(*, prog: str, stdout: TextIO, stderr: TextIO) -> CommandParser:
    """The parser of the serve command's options, writing its help and usage errors to the given streams."""
    parser = CommandParser(prog=prog, stdout_stream=stdout, stderr_stream=stderr)
    add_storage_options(parser)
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
    return parser


def run(args: argparse.Namespace, *, prog: str, stderr: TextIO) -> int:
    """Serve the store *args* name over the transport they choose, until the server stops; return the exit code.

    The options are checked before the store is opened, the store's database before the transport
    starts, and an interrupt or ``SIGTERM`` ends the server with ``EX_OK``.
    """
    storage = resolve_storage_args(args)
    if not storage.url:
        return report_error(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)

    transport: str = args.transport
    try:
        tools = _parse_tools_spec(args.tools, transport=transport)
        parsed_serve: _StdioServeArgs | _HttpServeArgs = (
            _parse_stdio_serve_args(args, tools) if transport == "stdio" else _parse_http_serve_args(args, tools)
        )
    except ValueError as exc:
        return report_error(stderr, prog, str(exc), EX_USAGE)

    try:
        transport_config = _transport_for(parsed_serve)
    except ValueError as exc:
        return report_error(stderr, prog, str(exc), EX_CONFIG)

    fs = open_kernel(storage.url, storage, prog=prog, stderr=stderr)
    if fs is None:
        return EX_CONFIG

    try:
        asyncio.run(_run_serve_async(fs, transport_config))
    except ValueError as exc:
        return report_error(stderr, prog, str(exc), EX_CONFIG)
    except RuntimeError as exc:
        return report_error(stderr, prog, str(exc), 1)
    except KeyboardInterrupt:
        return EX_OK
    return EX_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    prog: str = "python -m vfs.mcp",
) -> int:
    """Entry point of ``python -m vfs.mcp``: parse *argv* as the serve command's options and serve."""
    out_stream = stdout if stdout is not None else sys.stdout
    err_stream = stderr if stderr is not None else sys.stderr
    parser = serve_parser(prog=prog, stdout=out_stream, stderr=err_stream)
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return exit_code(exc)
    return run(args, prog=prog, stderr=err_stream)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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
    authority = parse_principal_authority(args.as_principal, actor=args.actor)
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


def _transport_for(parsed_serve: _StdioServeArgs | _HttpServeArgs) -> StdioTransport | HttpTransport:
    if isinstance(parsed_serve, _StdioServeArgs):
        return StdioTransport(
            authority=parsed_serve.authority,
            tools=parsed_serve.tools,
            allow_open=parsed_serve.allow_open,
        )
    return HttpTransport(
        token_verifier=_build_http_verifier(parsed_serve),
        host=parsed_serve.host,
        port=parsed_serve.port,
        tools=parsed_serve.tools,
        allow_open=parsed_serve.allow_open,
        allow_anonymous=parsed_serve.allow_anonymous,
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


def _build_http_verifier(http_args: _HttpServeArgs) -> PyJWTVerifier:
    key_spec = http_args.keys.spec
    public_keys: list[bytes] | dict[str, bytes]
    if http_args.keys.is_mapping:
        assert isinstance(key_spec, dict)
        public_keys = {kid: _read_key_file(path) for kid, path in key_spec.items()}
        key_entries = [(key_spec[kid], pem) for kid, pem in public_keys.items()]
    else:
        assert isinstance(key_spec, list)
        public_keys = [_read_key_file(path) for path in key_spec]
        key_entries = list(zip(key_spec, public_keys, strict=True))

    try:
        if isinstance(public_keys, list) and len(public_keys) == 1 and http_args.leeway == 0:
            return PyJWTVerifier(issuer=http_args.issuer, audience=http_args.audience, public_key=public_keys[0])
        return PyJWTVerifier(
            issuer=http_args.issuer, audience=http_args.audience, public_keys=public_keys, leeway=http_args.leeway
        )
    except (TypeError, ValueError) as exc:
        for path_str, pem in key_entries:
            try:
                PyJWTVerifier(issuer="vfs", audience="vfs", public_key=pem)
            except (TypeError, ValueError):
                msg = f"invalid RSA public key PEM in {path_str!r}"
                raise ValueError(msg) from None
        raise ValueError(str(exc)) from None


async def _run_serve_async(fs: AsyncVirtualFileSystem, transport_config: StdioTransport | HttpTransport) -> None:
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
        if (refused := await open_database(fs)) is not None:
            raise ValueError(refused)
        await serve(fs, transport=transport_config)
    except asyncio.CancelledError:
        return
    finally:
        if sigterm_installed:
            loop.remove_signal_handler(signal.SIGTERM)
        await fs.close()
