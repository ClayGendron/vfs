"""Probe A: the standard library's argparse holds the two forms of `vfs serve`.

Questions, each answered by a line of a_parser.out:
1. Can the positional APP and --db stand in one mutually exclusive group?
2. With allow_abbrev=False, is an abbreviated long option refused?
3. What does argparse print, and with what exit status, for a refusal?
4. What do `vfs`, `vfs --version` and `vfs serve --help` print, at COLUMNS=80?
5. Does an option repeated with action="append" collect every value?
Run: COLUMNS=80 uv run python a_parser.py > a_parser.out 2>&1
"""

import argparse
import contextlib
import io
import os
import sys

USAGE = (
    "vfs serve [--dir FOLDER] [--read-only] [--poll] [--tools cli|verbs]\n"
    "                 [--as NAME]\n"
    "       vfs serve (--db DATABASE | APP) [--transport stdio|http] [--as NAME]\n"
    "                 [--anonymous] [--tools cli|verbs] [--host HOST] [--port PORT]\n"
    "                 [--public-url URL] [--issuer URL] [--audience URL]\n"
    "                 [--jwks-url URL] [--public-key FILE]\n"
    "                 [--authorization-server URL] [--allow-host HOST]\n"
    "                 [--allow-origin ORIGIN]"
)

DESCRIPTION = (
    "Serve files to an MCP client. With no --db and no APP, serve the folder the command "
    "is run in, or the one --dir names, over stdio: the folder is read into .vfs/storage.db "
    "beside it and kept in step with the disk. With --db or APP, serve a database or a file "
    "system your code builds, over stdio or HTTP."
)


def build() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="vfs", allow_abbrev=False, description="Serve files to AI agents over the Model Context Protocol."
    )
    top.add_argument("--version", action="version", version="vfs 0.0.22")
    commands = top.add_subparsers(dest="command", required=True, metavar="COMMAND")
    serve = commands.add_parser(
        "serve",
        usage=USAGE,
        description=DESCRIPTION,
        allow_abbrev=False,
        help="serve a folder, a database or a file system your code builds",
    )
    folder = serve.add_argument_group("a folder")
    folder.add_argument("--dir", metavar="FOLDER", help="the folder to serve (default: the current folder)")
    folder.add_argument("--read-only", action="store_true", help="refuse every change, whatever .vfs/config.toml says")
    folder.add_argument("--poll", action="store_true", help="compare the folder on a timer instead of watching it")
    source = serve.add_argument_group("a database or a file system your code builds")
    which = source.add_mutually_exclusive_group()
    which.add_argument(
        "--db", metavar="DATABASE", help="a SQLite file, or a database URL such as postgresql+asyncpg://..."
    )
    which.add_argument(
        "app", nargs="?", metavar="APP", help="module:name, an AsyncVirtualFileSystem or a function that returns one"
    )
    source.add_argument(
        "--transport", choices=("stdio", "http"), default="stdio", metavar="stdio|http", help="(default: stdio)"
    )
    source.add_argument("--anonymous", action="store_true", help="over http, admit a request that carries no token")
    both = serve.add_argument_group("both forms")
    both.add_argument(
        "--tools", choices=("cli", "verbs"), metavar="cli|verbs", help="(default: cli over stdio, both over http)"
    )
    both.add_argument(
        "--as", dest="caller", metavar="NAME", help="over stdio, the caller every call is made for (default: local_mcp)"
    )
    http = serve.add_argument_group("http")
    http.add_argument("--host", default="127.0.0.1", help="the address to listen on (default: 127.0.0.1)")
    http.add_argument("--port", type=int, default=8000, help="the port to listen on (default: 8000)")
    http.add_argument("--public-url", metavar="URL", help="the URL clients reach the server by (default: http://HOST:PORT)")
    http.add_argument("--issuer", metavar="URL", help="the issuer whose tokens are accepted")
    http.add_argument(
        "--audience",
        metavar="URL",
        action="append",
        default=[],
        help="an address a token may be for; repeat for more (default: the address of each tool list served)",
    )
    http.add_argument("--jwks-url", metavar="URL", help="where the issuer publishes its signing keys")
    http.add_argument("--public-key", metavar="FILE", help="a file holding the issuer's one signing key as PEM")
    http.add_argument(
        "--authorization-server",
        metavar="URL",
        action="append",
        default=[],
        help="where a client signs in; repeat for more (default: the issuer)",
    )
    http.add_argument(
        "--allow-host", metavar="HOST", action="append", default=[], help="a further Host header value to accept"
    )
    http.add_argument(
        "--allow-origin", metavar="ORIGIN", action="append", default=[], help="a further Origin header value to accept"
    )
    return top


def run(argv: list[str]) -> None:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            parsed = build().parse_args(argv)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
            parsed = None
    print(f"$ vfs {' '.join(argv)}")
    print(f"  exit={code} stdout_bytes={len(out.getvalue())} stderr_bytes={len(err.getvalue())}")
    if parsed is not None:
        shown = {k: v for k, v in vars(parsed).items() if v not in (None, False, [])}
        print(f"  parsed={shown}")
    for name, text in (("stdout", out.getvalue()), ("stderr", err.getvalue())):
        for line in text.splitlines():
            print(f"  {name}| {line}")
    widest = max((len(line) for line in (out.getvalue() + err.getvalue()).splitlines()), default=0)
    print(f"  widest line: {widest} characters")


print(f"python {sys.version.split()[0]}, COLUMNS={os.environ.get('COLUMNS')}")
for argv in (
    [],
    ["--version"],
    ["serve"],
    ["serve", "--dir", "/home/ada/handbook", "--read-only"],
    ["serve", "app:fs", "--transport", "http", "--audience", "https://f/mcp", "--audience", "https://f/mcp/verbs"],
    ["serve", "--db", "files.db", "app:fs"],
    ["serve", "--pub", "https://f"],
    ["serve", "--port", "eighty"],
    ["serve", "--transport", "ftp"],
    ["--help"],
    ["serve", "--help"],
):
    run(argv)
