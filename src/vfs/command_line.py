"""The pieces every vfs command shares: exit codes, the parser, the storage options, and opening the store.

``vfs sh``, ``vfs rebuild`` and ``vfs serve`` read the same storage options,
refuse the same principals, open the store the same way and report a failure
as one line, ``<prog>: <message>``, with a BSD ``sysexits.h`` code. The ``vfs``
command is :mod:`vfs.cli`. The serve command is two modules: its options and
usage checks are :mod:`vfs.serve_options`, which a core install reads, and its
server is :mod:`vfs.mcp.command`, which lives beside the MCP server and is
loaded only once a line has passed those checks::

    storage = resolve_storage_args(args)
    if not storage.url:
        return report_error(
            sys.stderr, "vfs sh", "--url (or VFS_URL) is required", EX_USAGE
        )
    fs = open_kernel(storage.url, storage, prog="vfs sh", stderr=sys.stderr)
    if fs is None:
        return EX_CONFIG
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import TYPE_CHECKING, Any, Final, NamedTuple, NoReturn, TextIO

from vfs.authority import ANONYMOUS_NAME, SYSTEM_NAME, Authority, Principal, principal_id
from vfs.ops import RUNGS
from vfs.storage.backends import DatabaseStorage
from vfs.storage.grants import GRANT_LEVELS, Posture
from vfs.url import kernel_from_url

if TYPE_CHECKING:
    from vfs.base import AsyncVirtualFileSystem

EX_OK: Final[int] = 0
"""Successful termination."""

EX_USAGE: Final[int] = 64
"""Command-line usage error (BSD ``sysexits.h`` ``EX_USAGE``)."""

EX_CONFIG: Final[int] = 78
"""Configuration error: refused open mount, missing extra, bad URL/embedder/key (BSD ``EX_CONFIG``)."""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


class CommandParser(argparse.ArgumentParser):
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


class StorageArgs(NamedTuple):
    """The storage options of a command, each read from its flag or else its ``VFS_*`` variable, stripped.

    Attributes:
        url: The database URL, or ``None`` when neither ``--url`` nor ``VFS_URL`` names one.
        schema: The database schema, or ``None``.
        embedder: The embedder spec, or ``None``.
        posture: The root posture a new database is provisioned with.
    """

    url: str | None
    schema: str | None
    embedder: str | None
    posture: Posture


def add_storage_options(parser: argparse.ArgumentParser) -> None:
    """Add ``--url``, ``--schema``, ``--embedder`` and ``--posture`` to *parser*."""
    parser.add_argument("--url", default=None, help="Database URL (fallback: VFS_URL)")
    parser.add_argument("--schema", default=None, help="Database schema name (fallback: VFS_SCHEMA)")
    parser.add_argument(
        "--embedder",
        default=None,
        help="Embedder spec: hash[:dim], model2vec[:model], openai:<model>[@dim] (fallback: VFS_EMBEDDER)",
    )
    parser.add_argument(
        "--posture",
        choices=RUNGS,
        default="read_write",
        help="Default root posture when provisioning a new database (default: read_write)",
    )


def resolve_storage_args(args: argparse.Namespace) -> StorageArgs:
    """Read the storage options *args* holds, falling back to the ``VFS_*`` variables; blank reads as ``None``."""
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
    return StorageArgs(url=url, schema=schema, embedder=embedder, posture=posture)


def add_python_image_option(parser: argparse.ArgumentParser) -> None:
    """Add ``--python-image`` to *parser*, for a command whose callers may run Python."""
    parser.add_argument(
        "--python-image",
        default=None,
        help="File made by 'vfs python-image' that Python starts from (fallback: VFS_PYTHON_IMAGE)",
    )


def resolve_python_image(args: argparse.Namespace) -> str | None:
    """The file ``--python-image`` names, or else ``VFS_PYTHON_IMAGE``; blank reads as ``None``."""
    named = args.python_image if args.python_image is not None else os.environ.get("VFS_PYTHON_IMAGE")
    return None if named is None else named.strip() or None


def parse_principal_authority(as_principal: str, *, actor: str | None = None) -> Authority:
    """The authority an ``--as`` name, and an optional ``--actor`` service, run a command as.

    The anonymous name is the anonymous caller; any other valid name is that user, on whose behalf
    *actor* acts when given. Raises ``ValueError`` naming the flag for the system name, an invalid
    name, or an actor beside the anonymous caller.
    """
    name = as_principal.strip()
    if name == SYSTEM_NAME:
        msg = f"--as {SYSTEM_NAME!r} is refused: CLI commands never run as system"
        raise ValueError(msg)
    if name == ANONYMOUS_NAME:
        if actor is not None:
            msg = "--actor requires a named non-anonymous --as principal"
            raise ValueError(msg)
        return Authority.anonymous()
    validated = principal_id(as_principal)
    if validated is None:
        msg = f"invalid --as principal {as_principal!r}"
        raise ValueError(msg)
    user = Principal(validated, kind="user")
    if actor is not None:
        validated_actor = principal_id(actor)
        if validated_actor is None:
            msg = f"invalid --actor service id {actor!r}"
            raise ValueError(msg)
        return Authority.on_behalf_of({user}, actor=Principal(validated_actor, kind="service"))
    return Authority.of(user)


def exit_code(exc: SystemExit) -> int:
    """The exit code a parser's ``SystemExit`` carries: ``EX_OK`` for none, 1 for a message."""
    if exc.code is None:
        return EX_OK
    if isinstance(exc.code, int):
        return exc.code
    return 1


# ---------------------------------------------------------------------------
# Opening the store and reporting
# ---------------------------------------------------------------------------


def report_error(stderr: TextIO, prog: str, message: str, code: int) -> int:
    """Write ``<prog>: <message>`` to *stderr* and return *code*."""
    stderr.write(f"{prog}: {message}\n")
    return code


def open_kernel(
    url: str, storage: StorageArgs, *, prog: str, stderr: TextIO, python_image: str | None = None
) -> AsyncVirtualFileSystem | None:
    """Build the file system *url* names with the *storage* options, or report why it cannot be and return ``None``.

    *python_image* is the file Python starts from. Nothing is connected or read yet: :func:`open_database` is the
    first touch.
    """
    try:
        return kernel_from_url(
            url,
            schema=storage.schema,
            embedder=storage.embedder,
            posture=storage.posture,
            python_image=python_image,
        )
    except (ImportError, TypeError, ValueError) as exc:
        report_error(stderr, prog, str(exc), EX_CONFIG)
        return None


async def open_database(fs: AsyncVirtualFileSystem) -> str | None:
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


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _masked(text: str, secret: str | None) -> str:
    """*text* on one line, with every occurrence of *secret* replaced by ``***``."""
    line = " ".join(text.split())
    return line.replace(secret, "***") if secret else line
