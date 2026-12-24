"""The serve command's options and their usage checks, which a core install reads without the MCP extra.

``vfs serve`` and ``python -m vfs.mcp`` take the same options. This module holds
the option table and every check that needs nothing but the line itself, so a
core install prints ``vfs serve --help`` and reports a usage error as
``EX_USAGE`` before anything looks for the extra. It imports nothing from
:mod:`vfs.mcp` and nothing from the extra's packages. Building the transport,
reading a key file and running the server belong to :mod:`vfs.mcp.command`,
which takes the checked options::

    parser = serve_parser(prog="vfs serve", stdout=sys.stdout, stderr=sys.stderr)
    args = parser.parse_args(argv)
    try:
        options = checked_serve_options(args)
    except ValueError as exc:
        return report_error(sys.stderr, "vfs serve", str(exc), EX_USAGE)
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, NamedTuple, TextIO

from vfs.command_line import (
    CommandParser,
    StorageArgs,
    add_python_image_option,
    add_storage_options,
    parse_principal_authority,
    resolve_python_image,
    resolve_storage_args,
)

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence

    from vfs.authority import Authority


class KeyEntries(NamedTuple):
    """The JWT public key files a line names, with their syntax checked and no file read.

    Attributes:
        spec: The file paths in the order given, or a mapping of ``kid`` to file path.
        is_mapping: Whether the entries were written as ``kid=path``.
    """

    spec: list[str] | dict[str, str]
    is_mapping: bool


class StdioServeOptions(NamedTuple):
    """The checked options of a stdio server.

    Attributes:
        authority: The caller every call on the stream runs as.
        tools: The tool surface: ``"cli"``, ``"verbs"``, a set of tool names, or ``None`` for the default.
        allow_open: Whether a mount anyone may write to is served.
    """

    authority: Authority
    tools: str | frozenset[str] | None
    allow_open: bool


class HttpServeOptions(NamedTuple):
    """The checked options of a Streamable HTTP server.

    Attributes:
        host: The bind host.
        port: The bind port, 0 to 65535.
        issuer: The JWT issuer a bearer token must name.
        audience: The JWT audience a bearer token must name.
        keys: The public key files, named and not yet read.
        leeway: The clock skew in seconds; its bounds are the verifier's to judge.
        tools: The tool surface, as on stdio.
        allow_open: Whether a mount anyone may write to is served.
        allow_anonymous: Whether a request with no bearer token is served.
    """

    host: str
    port: int
    issuer: str
    audience: str
    keys: KeyEntries
    leeway: float
    tools: str | frozenset[str] | None
    allow_open: bool
    allow_anonymous: bool


class ServeOptions(NamedTuple):
    """A serve line that passed every usage check.

    Attributes:
        url: The database URL, never blank.
        storage: The storage options the store is opened with.
        transport: The options of the transport the line chose.
        python_image: The file Python starts from, named and not yet read, or ``None``.
    """

    url: str
    storage: StorageArgs
    transport: StdioServeOptions | HttpServeOptions
    python_image: str | None


# ---------------------------------------------------------------------------
# The option table
# ---------------------------------------------------------------------------


def add_serve_options(parser: argparse.ArgumentParser) -> None:
    """Add the storage options and every serve option to *parser*."""
    add_storage_options(parser)
    add_python_image_option(parser)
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


def serve_parser(*, prog: str, stdout: TextIO, stderr: TextIO) -> CommandParser:
    """The parser of the serve command's options, writing its help and usage errors to the given streams."""
    parser = CommandParser(prog=prog, stdout_stream=stdout, stderr_stream=stderr)
    add_serve_options(parser)
    return parser


# ---------------------------------------------------------------------------
# The usage checks
# ---------------------------------------------------------------------------


def checked_serve_options(args: argparse.Namespace) -> ServeOptions:
    """The options *args* hold, once every check that needs only the line has passed.

    Raises ``ValueError`` with the line to report as a usage error: no database URL, a tool
    surface that cannot be read, a flag of the other transport, a refused ``--as`` or ``--actor``
    name, or an HTTP setting that is missing or malformed. No file is read, no store is opened
    and nothing of the MCP extra is loaded.
    """
    storage = resolve_storage_args(args)
    if not storage.url:
        msg = "--url (or VFS_URL) is required"
        raise ValueError(msg)
    transport: str = args.transport
    tools = _parse_tools_spec(args.tools, transport=transport)
    chosen = _parse_stdio_serve_args(args, tools) if transport == "stdio" else _parse_http_serve_args(args, tools)
    return ServeOptions(url=storage.url, storage=storage, transport=chosen, python_image=resolve_python_image(args))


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


def _parse_stdio_serve_args(args: argparse.Namespace, tools: str | frozenset[str] | None) -> StdioServeOptions:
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
    return StdioServeOptions(authority=authority, tools=tools, allow_open=bool(args.allow_open))


def normalize_bind_host(host: str) -> str:
    """Strip surrounding whitespace and optional IPv6 brackets from a bind *host*."""
    cleaned = host.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _parse_http_serve_args(args: argparse.Namespace, tools: str | frozenset[str] | None) -> HttpServeOptions:
    if args.as_principal is not None or args.actor is not None:
        msg = "--as and --actor may only be used with --transport stdio"
        raise ValueError(msg)
    raw_host = args.host if args.host is not None else "127.0.0.1"
    host = normalize_bind_host(raw_host)
    if not host:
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
    return HttpServeOptions(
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


def _parse_key_entries(raw_entries: Sequence[str]) -> KeyEntries:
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
        return KeyEntries(spec=paths, is_mapping=False)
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
    return KeyEntries(spec=mapping, is_mapping=True)
