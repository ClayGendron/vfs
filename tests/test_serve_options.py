"""Tests for the serve command's options: read and checked on a core install, before the MCP extra is loaded."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from typing import TYPE_CHECKING, NamedTuple

import pytest

from tests.support import command_line as command_line_support
from vfs.authority import Authority, Principal
from vfs.cli import _run
from vfs.command_line import EX_CONFIG, EX_OK, EX_USAGE
from vfs.serve_options import (
    HttpServeOptions,
    KeyEntries,
    StdioServeOptions,
    checked_serve_options,
    serve_parser,
)

if TYPE_CHECKING:
    from pathlib import Path as FsPath

URL = "sqlite+aiosqlite:///:memory:"
HTTP = ["serve", "--url", URL, "--transport", "http"]

# Every kind of usage error the serve command reports, each of which a core install must report the same way.
USAGE_ERRORS: dict[str, list[str]] = {
    "as-system": ["serve", "--url", URL, "--as", "system"],
    "as-system-without-url": ["serve", "--as", "system"],
    "unknown-flag": ["serve", "--bogus"],
    "unknown-flag-and-positional": ["serve", "--url", URL, "--bogus", "x", "extra"],
    "missing-url": ["serve"],
    "unknown-transport": ["serve", "--transport", "nope"],
    "missing-as-on-stdio": ["serve", "--url", URL],
    "http-flags-beside-stdio": ["serve", "--url", URL, "--as", "alice", "--host", "h", "--port", "1", "--leeway", "0"],
    "allow-anonymous-beside-stdio": ["serve", "--url", URL, "--as", "alice", "--allow-anonymous"],
    "actor-beside-anon": ["serve", "--url", URL, "--as", "anon", "--actor", "svc"],
    "invalid-principal": ["serve", "--url", URL, "--as", "group:eng"],
    "blank-tools": ["serve", "--url", URL, "--as", "alice", "--tools", ""],
    "cli-beside-a-verb-on-stdio": ["serve", "--url", URL, "--as", "alice", "--tools", "cli,read"],
    "as-on-http": [*HTTP, "--as", "alice"],
    "bad-port": [*HTTP, "--port", "abc"],
    "missing-issuer": HTTP,
    "missing-public-key": [*HTTP, "--issuer", "i", "--audience", "a"],
    "mixed-key-forms": [*HTTP, "--issuer", "i", "--audience", "a", "--public-key", "a.pem", "--public-key", "k=b.pem"],
    "bad-leeway": [*HTTP, "--issuer", "i", "--audience", "a", "--public-key", "a.pem", "--leeway", "soon"],
}
# Lines with nothing wrong in them, which only the missing extra stops.
WELL_FORMED: dict[str, list[str]] = {
    "stdio": ["serve", "--url", URL, "--as", "alice"],
    "http": [*HTTP, "--issuer", "i", "--audience", "a", "--public-key", "/no/such/key.pem"],
}
HELP = ["serve", "--help"]

# Runs each argument list in an interpreter where the extra's packages cannot be imported, as a core install.
CORE_INSTALL_PROBE = """
import io, json, os, sys
for name in ("mcp", "mcp_types", "jwt", "starlette", "uvicorn"):
    sys.modules[name] = None
for key in [key for key in os.environ if key.startswith("VFS_")]:
    del os.environ[key]
import vfs.command_line
from vfs.cli import _run

opened = []
real = vfs.command_line.kernel_from_url
vfs.command_line.kernel_from_url = lambda *args, **kwargs: opened.append(args) or real(*args, **kwargs)
outcomes = {}
for name, argv in json.loads(sys.argv[1]).items():
    out, err = io.StringIO(), io.StringIO()
    code = _run(argv, stdout=out, stderr=err)
    # The serving edge is the package vfs.mcp; vfs.mcp_servers, which connects to servers, is core.
    edge = [m for m in sys.modules if m == "vfs.mcp" or m.startswith("vfs.mcp.")]
    loaded = sorted(m for m in edge if sys.modules[m] is not None)
    outcomes[name] = [code, out.getvalue(), err.getvalue(), len(opened), loaded]
print(json.dumps(outcomes))
"""


class _Outcome(NamedTuple):
    """What one ``vfs`` line did: its exit code and streams, the stores opened so far, the MCP modules loaded."""

    code: int
    stdout: str
    stderr: str
    stores_opened: int
    mcp_modules: list[str]


@pytest.fixture(autouse=True)
def clear_vfs_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure ambient ``VFS_*`` environment variables never leak into a command."""
    command_line_support.clear_vfs_env(monkeypatch)


@pytest.fixture(scope="module")
def on_a_core_install() -> dict[str, _Outcome]:
    """Every case of this file run once, in order, in one interpreter that cannot import the extra's packages."""
    cases = {"help": HELP, **USAGE_ERRORS, **WELL_FORMED}
    done = subprocess.run(
        [sys.executable, "-c", CORE_INSTALL_PROBE, json.dumps(cases)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    return {name: _Outcome(*outcome) for name, outcome in json.loads(done.stdout).items()}


def _with_the_extra(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = _run(argv, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------------------
# The order of the checks on a core install: usage, then the extra
# ---------------------------------------------------------------------------


def test_serve_help_on_a_core_install_is_the_help_printed_with_the_extra(
    on_a_core_install: dict[str, _Outcome],
) -> None:
    """``vfs serve --help`` needs no extra: it prints the same text and exits ``EX_OK``."""
    code, stdout, stderr = _with_the_extra(HELP)
    assert (code, stderr) == (EX_OK, "")
    assert "--transport {stdio,http}" in stdout
    core = on_a_core_install["help"]
    assert (core.code, core.stdout, core.stderr) == (EX_OK, stdout, "")
    assert core.mcp_modules == []


@pytest.mark.parametrize("name", USAGE_ERRORS)
def test_a_serve_usage_error_on_a_core_install_is_reported_as_it_is_with_the_extra(
    name: str, on_a_core_install: dict[str, _Outcome]
) -> None:
    """A usage error exits ``EX_USAGE`` with its own message, before the extra is looked for or a store opened."""
    code, stdout, stderr = _with_the_extra(USAGE_ERRORS[name])
    assert (code, stdout) == (EX_USAGE, "")
    assert stderr
    assert "vfs-py[mcp]" not in stderr
    core = on_a_core_install[name]
    assert (core.code, core.stdout, core.stderr) == (EX_USAGE, "", stderr)
    assert core.stores_opened == 0
    assert core.mcp_modules == []


@pytest.mark.parametrize("name", WELL_FORMED)
def test_a_well_formed_serve_line_on_a_core_install_names_the_extra_and_opens_no_store(
    name: str, on_a_core_install: dict[str, _Outcome]
) -> None:
    """With nothing wrong in the line, the missing extra is the refusal: ``EX_CONFIG``, the hint, no store opened."""
    core = on_a_core_install[name]
    assert (core.code, core.stdout) == (EX_CONFIG, "")
    assert core.stderr.startswith("vfs serve: ")
    assert core.stderr.endswith("install vfs-py[mcp]\n")
    assert core.stderr.count("\n") == 1
    assert core.stores_opened == 0
    assert core.mcp_modules == []


# ---------------------------------------------------------------------------
# The checked options
# ---------------------------------------------------------------------------


def _parsed(*argv: str) -> object:
    parser = serve_parser(prog="vfs serve", stdout=io.StringIO(), stderr=io.StringIO())
    return checked_serve_options(parser.parse_args(list(argv)))


def test_checked_stdio_options_carry_the_store_and_the_caller() -> None:
    options = _parsed("--url", f" {URL} ", "--as", "alice", "--actor", "svc", "--tools", "read, ls", "--allow-open")
    authority = Authority.on_behalf_of({Principal("alice", kind="user")}, actor=Principal("svc", kind="service"))
    assert options == (
        URL,
        (URL, None, None, "read_write"),
        StdioServeOptions(authority=authority, tools=frozenset({"read", "ls"}), allow_open=True),
        None,
    )


def test_checked_http_options_name_the_key_files_and_read_none(tmp_path: FsPath) -> None:
    """The key files are named, with their syntax checked; reading one is the serve command's work."""
    missing = str(tmp_path / "missing.pem")
    keyed = ["--issuer", " i ", "--audience", "a", "--public-key", f"k1={missing}"]
    options = _parsed(*HTTP[1:], *keyed, "--port", "0", "--tools", "cli", "--python-image", "/srv/python.image")
    assert options == (
        URL,
        (URL, None, None, "read_write"),
        HttpServeOptions(
            host="127.0.0.1",
            port=0,
            issuer="i",
            audience="a",
            keys=KeyEntries(spec={"k1": missing}, is_mapping=True),
            leeway=0.0,
            tools="cli",
            allow_open=False,
            allow_anonymous=False,
        ),
        "/srv/python.image",
    )


@pytest.mark.parametrize("name", [name for name in USAGE_ERRORS if not name.startswith("unknown-")])
def test_checked_options_refuse_a_usage_error_with_the_line_the_command_reports(name: str) -> None:
    """Each refusal is a ``ValueError`` whose text is the command's one line on stderr."""
    _code, _stdout, reported = _with_the_extra(USAGE_ERRORS[name])
    with pytest.raises(ValueError, match=r".") as refused:
        _parsed(*USAGE_ERRORS[name][1:])
    assert reported == f"vfs serve: {refused.value}\n"
