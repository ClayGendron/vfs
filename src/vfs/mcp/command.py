"""The serve command: ``vfs serve`` and ``python -m vfs.mcp`` build their transport here and run the MCP server.

The options and their usage checks are :mod:`vfs.serve_options`, which needs no
extra. :func:`run` turns checked options into a transport and serves the store
until the server stops, and :func:`main` is ``python -m vfs.mcp``. The ``vfs``
command in :mod:`vfs.cli` loads this module only once a ``serve`` line has
passed its usage checks, so the core install never imports the MCP stack::

    parser = serve_parser(prog="vfs serve", stdout=sys.stdout, stderr=sys.stderr)
    options = checked_serve_options(parser.parse_args(argv))
    code = run(options, prog="vfs serve", stderr=sys.stderr)

A refused setting, key file or store exits ``EX_CONFIG`` with one line on stderr.
"""

from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path as FsPath
from typing import TYPE_CHECKING, Final, TextIO

from vfs.command_line import EX_CONFIG, EX_OK, EX_USAGE, exit_code, open_database, open_kernel, report_error
from vfs.mcp.auth import PyJWTVerifier
from vfs.mcp.serve import HttpTransport, StdioTransport, serve
from vfs.serve_options import (
    HttpServeOptions,
    ServeOptions,
    StdioServeOptions,
    checked_serve_options,
    serve_parser,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.base import AsyncVirtualFileSystem

MAX_KEY_FILE_BYTES: Final[int] = 64 * 1024
"""Maximum size in bytes read from a single JWT public key file (64 KiB)."""


# ---------------------------------------------------------------------------
# The serve command
# ---------------------------------------------------------------------------


def run(options: ServeOptions, *, prog: str, stderr: TextIO) -> int:
    """Serve the store *options* name over the transport they choose, until the server stops; return the exit code.

    The key files are read and the transport built before the store is opened, the store's database
    is opened before the transport starts, and an interrupt or ``SIGTERM`` ends the server with ``EX_OK``.
    """
    try:
        transport_config = _transport_for(options.transport)
    except ValueError as exc:
        return report_error(stderr, prog, str(exc), EX_CONFIG)

    fs = open_kernel(options.url, options.storage, prog=prog, stderr=stderr, python_image=options.python_image)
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
    """Entry point of ``python -m vfs.mcp``: read *argv* as the serve command's options, check them and serve."""
    out_stream = stdout if stdout is not None else sys.stdout
    err_stream = stderr if stderr is not None else sys.stderr
    parser = serve_parser(prog=prog, stdout=out_stream, stderr=err_stream)
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
        options = checked_serve_options(args)
    except SystemExit as exc:
        return exit_code(exc)
    except ValueError as exc:
        return report_error(err_stream, prog, str(exc), EX_USAGE)
    return run(options, prog=prog, stderr=err_stream)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _transport_for(chosen: StdioServeOptions | HttpServeOptions) -> StdioTransport | HttpTransport:
    if isinstance(chosen, StdioServeOptions):
        return StdioTransport(
            authority=chosen.authority,
            tools=chosen.tools,
            allow_open=chosen.allow_open,
        )
    return HttpTransport(
        token_verifier=_build_http_verifier(chosen),
        host=chosen.host,
        port=chosen.port,
        tools=chosen.tools,
        allow_open=chosen.allow_open,
        allow_anonymous=chosen.allow_anonymous,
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


def _build_http_verifier(http_args: HttpServeOptions) -> PyJWTVerifier:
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
