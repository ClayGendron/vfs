"""Command-line entry point for ``vfs serve``, ``vfs sh``, ``vfs rebuild``, and ``vfs python-image``.

The core install owns ``vfs --help``, ``vfs --version``, ``vfs sh``,
``vfs rebuild``, and ``vfs python-image`` without importing ``vfs.mcp``, ``mcp``, ``mcp_types``,
``pyjwt``, ``starlette``, or ``uvicorn``. It owns ``vfs serve --help`` and
every ``serve`` usage error too: the options and their checks are
:mod:`vfs.serve_options`. :mod:`vfs.mcp.command`, which builds the transport
and runs the server, is imported only once a ``serve`` line has passed those
checks, and a missing ``vfs-py[mcp]`` extra then exits ``EX_CONFIG``.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from importlib.metadata import version as _pkg_version
from typing import TYPE_CHECKING, Any, Final, TextIO

from vfs.authority import Authority
from vfs.command_line import (
    EX_CONFIG,
    EX_OK,
    EX_USAGE,
    CommandParser,
    add_python_image_option,
    add_storage_options,
    exit_code,
    open_database,
    open_kernel,
    parse_principal_authority,
    report_error,
    resolve_python_image,
    resolve_storage_args,
)
from vfs.paths import resolve_path
from vfs.programs.image import save_python_image
from vfs.results.render import render_errors
from vfs.serve_options import add_serve_options, checked_serve_options
from vfs.storage.protocol import SupportsRebuild

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence


_SERVE_HELP: Final[str] = "Serve a vfs store over MCP (stdio or Streamable HTTP)"
_SERVE_MODULE: Final[str] = "vfs.mcp.command"


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``vfs`` console script."""
    return _run(argv)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _build_main_parser(*, prog: str, stdout: TextIO, stderr: TextIO) -> CommandParser:
    parser = CommandParser(prog=prog, stdout_stream=stdout, stderr_stream=stderr)
    parser.add_argument("--version", action="version", version=f"vfs {_pkg_version('vfs-py')}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_p = subparsers.add_parser("serve", help=_SERVE_HELP, stdout_stream=stdout, stderr_stream=stderr)
    add_serve_options(serve_p)

    sh_p = subparsers.add_parser(
        "sh",
        help="Run one shell line or an interactive REPL against a vfs store",
        stdout_stream=stdout,
        stderr_stream=stderr,
    )
    add_storage_options(sh_p)
    add_python_image_option(sh_p)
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
    add_storage_options(rebuild_p)
    rebuild_p.add_argument(
        "--refresh", action="store_true", default=False, help="Run incremental refresh instead of full rebuild"
    )

    image_p = subparsers.add_parser(
        "python-image",
        help="Make the file every run of Python starts from, as an application is built",
        stdout_stream=stdout,
        stderr_stream=stderr,
    )
    image_p.add_argument("path", help="The file to write; one already there is replaced")

    return parser


def _handle_serve(args: argparse.Namespace, *, prog: str, stderr: TextIO) -> int:
    try:
        options = checked_serve_options(args)
    except ValueError as exc:
        return report_error(stderr, prog, str(exc), EX_USAGE)
    # The usage checks are done; only now is the module that needs the MCP extra loaded.
    try:
        command = importlib.import_module(_SERVE_MODULE)
    except ImportError as exc:
        detail = str(exc) if "vfs-py[mcp]" in str(exc) else f"{exc} (install vfs-py[mcp])"
        return report_error(stderr, prog, detail, EX_CONFIG)
    return command.run(options, prog=prog, stderr=stderr)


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
        if (refused := await open_database(fs)) is not None:
            return report_error(stderr, prog, refused, EX_CONFIG)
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
    storage = resolve_storage_args(args)
    if not storage.url:
        return report_error(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)
    if args.shell_command is not None and args.line is not None:
        return report_error(stderr, prog, "pass either -c LINE or a positional line, not both", EX_USAGE)

    if args.as_principal is None:
        authority = Authority.anonymous()
    else:
        try:
            authority = parse_principal_authority(args.as_principal)
        except ValueError as exc:
            return report_error(stderr, prog, str(exc), EX_USAGE)

    resolved = resolve_path(args.cwd, mutation=False)
    if resolved.path is None:
        return report_error(stderr, prog, f"invalid --cwd {args.cwd!r}: {resolved.error}", EX_USAGE)

    fs = open_kernel(storage.url, storage, prog=prog, stderr=stderr, python_image=resolve_python_image(args))
    if fs is None:
        return EX_CONFIG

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
        if (refused := await open_database(fs)) is not None:
            return report_error(stderr, prog, refused, EX_CONFIG)
        root_storage = fs.mounts()[0].storage
        if not isinstance(root_storage, SupportsRebuild):
            return report_error(stderr, prog, "root storage backend does not support rebuild", EX_CONFIG)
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
    storage = resolve_storage_args(args)
    if not storage.url:
        return report_error(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)
    fs = open_kernel(storage.url, storage, prog=prog, stderr=stderr)
    if fs is None:
        return EX_CONFIG
    return asyncio.run(_run_rebuild_async(fs, refresh=bool(args.refresh), prog=prog, stdout=stdout, stderr=stderr))


def _handle_python_image(path: str, *, prog: str, stdout: TextIO, stderr: TextIO) -> int:
    """Make the image of Python and save it at *path*. No database is opened and nothing is downloaded."""
    if not path.strip():
        return report_error(stderr, prog, "the path must not be blank", EX_USAGE)
    try:
        save_python_image(path)
    except Exception as exc:
        return report_error(stderr, prog, " ".join(f"{exc}".split()) or type(exc).__name__, EX_CONFIG)
    stdout.write(f"{path}\n")
    return EX_OK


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
        return exit_code(exc)

    if args.command == "serve":
        return _handle_serve(args, prog=f"{prog} serve", stderr=err_stream)
    if args.command == "sh":
        return _handle_sh(args, prog=f"{prog} sh", stdin=in_stream, stdout=out_stream, stderr=err_stream)
    if args.command == "python-image":
        return _handle_python_image(args.path, prog=f"{prog} python-image", stdout=out_stream, stderr=err_stream)
    return _handle_rebuild(args, prog=f"{prog} rebuild", stdout=out_stream, stderr=err_stream)
