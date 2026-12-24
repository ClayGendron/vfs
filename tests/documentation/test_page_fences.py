"""Run the Python of the pages a reader follows as one notebook a page, and hold what each cell prints.

Every ``python`` fence of the pages named here runs, in order. None is left out. Two things
stand in for what a test may not start: a connected server, named by a URL or by a command,
is a server of the SDK in this process; and ``serve`` checks its settings and the open
postures as it does for a host, and returns where it would bind a socket or read standard
input.
"""

from __future__ import annotations

import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import mcp.types as types
import pytest
from mcp.server.lowlevel.server import Server

from mcp import Client
from tests.support.pages import fences, run_python_fences
from tests.support.tokens import public_pem
from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.mcp.serve import _check_open_postures
from vfs.mcp.verb_tool import verb_tools
from vfs.mcp_servers import owner as owner_module

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

DOCUMENTATION: Final = Path(__file__).resolve().parents[2] / "documentation"

SYSTEM: Final = Authority.system()
ALICE: Final = Authority.of(Principal("alice"))
ANN: Final = Authority.of(Principal("ann"))
ANON: Final = Authority.anonymous()

PAGES: Final = (
    "how-to/give-each-caller-a-home.md",
    "how-to/give-an-agent-a-tool.md",
    "how-to/give-an-agent-skills.md",
    "how-to/expose-over-mcp.md",
    "how-to/connect-an-mcp-server.md",
    "how-to/take-vfs-to-production.md",
    "reference/shell.md",
)


# Fenced blocks and code spans, which may hold anything, and then what Markdown reads as HTML.
_CODE: Final = re.compile(r"^```.*?^```|`[^`\n]*`", re.MULTILINE | re.DOTALL)
_HTML: Final = re.compile(r"<!--|</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>")


@pytest.mark.parametrize("name", PAGES)
def test_every_python_fence_of_the_page_runs(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page = (DOCUMENTATION / name).read_text(encoding="utf-8")
    blocks = [block for block in fences(page) if block.language == "python"]
    assert blocks and not any(block.skipped for block in blocks)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(owner_module, "open_mcp_client", _in_process)
    serve_module = sys.modules["vfs.mcp.serve"]
    for transport in ("_serve_stdio", "_serve_http"):
        monkeypatch.setattr(serve_module, transport, _served)
    assert run_python_fences(page, _left_to_the_reader(name)) == []


def test_no_page_holds_html_which_the_site_does_not_draw() -> None:
    """Guards a page with a comment or a tag in it, which the site refuses to build."""
    held = {}
    for page in sorted(DOCUMENTATION.rglob("*.md")):
        prose = _CODE.sub("", page.read_text(encoding="utf-8"))
        if found := _HTML.findall(prose):
            held[str(page.relative_to(DOCUMENTATION))] = found
    assert held == {}


def test_the_page_lists_the_verbs_that_are_served() -> None:
    page = (DOCUMENTATION / "how-to/expose-over-mcp.md").read_text(encoding="utf-8")
    [listed] = re.findall(r"^- \*\*`/mcp/verbs`\*\* exposes [^(]*\(([^)]*)\)", page, flags=re.MULTILINE)
    served = verb_tools(AsyncVirtualFileSystem().capabilities(), revision="2025-06-18")
    assert sorted(re.findall(r"`(\w+)`", listed)) == sorted(made.name for made in served)


def test_the_file_system_the_page_serves_runs_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page = (DOCUMENTATION / "how-to/expose-over-mcp.md").read_text(encoding="utf-8")
    first = next(block for block in fences(page) if block.language == "python")
    asked = 'run = await fs.cli("echo ready", authority=alice)\nassert run.stdout == "ready\\n", run.stderr'
    monkeypatch.chdir(tmp_path)
    assert run_python_fences(f"```python\n{first.body}\n{asked}\n```", {"alice": ALICE}) == []


async def test_a_posture_at_a_tools_own_path_closes_it_and_leaves_the_shell() -> None:
    @tool
    def shout(text: str) -> str:
        return text.upper()

    fs = AsyncVirtualFileSystem()
    fs.add_tool(shout)
    assert (await fs.write(path="/a.md", content="hello\n", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    line = "cat /a.md; shout hi"
    # The tree's read opens the tool to a caller with no name.
    assert (await fs.cli(line, authority=ANON)).stdout == "hello\nHI"
    with pytest.raises(ValueError, match="/bin/shout"):
        await _check_open_postures(fs, allow_open=False)
    assert (await fs.set_posture("/bin/shout", "list", authority=SYSTEM)).success
    await _check_open_postures(fs, allow_open=False)
    for caller in (ALICE, ANON):
        run = await fs.cli(line, authority=caller)
        assert (run.stdout, run.exit_code) == ("hello\n", 126), caller
    # At /bin itself the same posture takes the shell's words as well.
    assert (await fs.set_posture("/bin", "list", authority=SYSTEM)).success
    run = await fs.cli("cat /a.md", authority=ALICE)
    assert (run.stdout, run.exit_code) == ("", 126)
    await fs.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _left_to_the_reader(name: str) -> dict[str, Any]:
    """The names the page *name* uses and does not make."""
    if name == "how-to/expose-over-mcp.md":
        return {"public_key_pem": public_pem()}
    if name == "how-to/connect-an-mcp-server.md":
        return {"traffic_token": "t-1", "key": "k-1", "tokens": {"ada": "t-2"}}
    if name == "reference/shell.md":
        return {"fs": AsyncVirtualFileSystem(), "alice": ALICE, "ann": ANN}
    return {}


async def _list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
    properties = {"query": {"type": "string"}, "limit": {"type": "integer", "default": 3}}
    schema = {"type": "object", "properties": properties, "required": ["query"]}
    return types.ListToolsResult(tools=[types.Tool(name="geocode", input_schema=schema)])


async def _call_tool(_ctx: Any, params: Any) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=str(params.arguments["query"]))])


@asynccontextmanager
async def _in_process(_target: Any, **_bounds: Any) -> AsyncGenerator[Any]:
    """A client of one server in this process, whatever URL or command it was to reach."""
    server: Server[Any] = Server("pages", on_list_tools=_list_tools, on_call_tool=_call_tool)
    async with Client(server, cache=None, input_required_max_rounds=0) as client:
        yield client


async def _served(_fs: AsyncVirtualFileSystem, _config: object) -> None:
    """Stand where ``serve`` would open its transport."""
