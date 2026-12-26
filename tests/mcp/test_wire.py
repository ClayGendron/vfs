"""End-to-end MCP wire tests for ``cli``, permanent-removal exclusion, revisions, and 10k listings."""

from __future__ import annotations

import base64
import contextlib
from typing import TYPE_CHECKING, Any

import mcp_types
import mcp_types.methods
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from tests.mcp.conftest import SYSTEM, mcp_http_client
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority, Principal
from vfs.mcp import HttpTransport, http_app
from vfs.mcp.budgets import WireBudgets
from vfs.mcp.line_tool import call_cli
from vfs.mcp.reply import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS, Revision
from vfs.models import Entry
from vfs.paths import Path

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

ALL_REVISIONS = tuple(sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS))
# A revision takes structured content or text alone, and nothing else about it reaches an image: one of each.
BOTH_FORMS: tuple[Revision, ...] = ("2024-11-05", "2025-06-18")
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
ALICE_AUTH = Authority.on_behalf_of({Principal("alice")}, actor=Principal("service:mcp", kind="service"))
BOB_AUTH = Authority.on_behalf_of({Principal("bob")}, actor=Principal("service:mcp", kind="service"))


@contextlib.asynccontextmanager
async def _mcp_session(
    app: Any,
    endpoint: str = "/mcp",
    *,
    token: str | None = None,
) -> AsyncGenerator[ClientSession]:
    headers = {"Authorization": f"Bearer {token}"} if token is not None else None
    async with (
        mcp_http_client(app, headers=headers) as hc,
        streamable_http_client(f"http://127.0.0.1:8000{endpoint}", http_client=hc) as (read_s, write_s),
        ClientSession(read_s, write_s) as sess,
    ):
        await sess.initialize()
        yield sess


@pytest.fixture
async def cli_app() -> AsyncIterator[Any]:
    """HTTP ``/mcp`` app serving ``cli`` over a seeded in-memory VFS."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/notes/a.md", content="hello world\n", parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/", "bob", "read", authority=SYSTEM)).success
        yield await http_app(fs, HttpTransport(token_verifier=verifier(), tools="cli"))
    finally:
        await fs.close()


@pytest.fixture
async def removal_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[AsyncVirtualFileSystem, Any, list[Any], list[Any]]]:
    """VFS + HTTP app with spies on ``fs.destroy`` and ``fs.delete``."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.write(path="/keep.md", content="important", authority=SYSTEM)).success
        assert (await fs.write(path="/trashable.md", content="soft", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

        destroy_calls: list[Any] = []
        delete_calls: list[Any] = []
        orig_destroy = fs.destroy
        orig_delete = fs.delete

        async def spy_destroy(*args: Any, **kwargs: Any) -> Any:
            destroy_calls.append((args, kwargs))
            return await orig_destroy(*args, **kwargs)

        async def spy_delete(*args: Any, **kwargs: Any) -> Any:
            delete_calls.append((args, kwargs))
            return await orig_delete(*args, **kwargs)

        monkeypatch.setattr(fs, "destroy", spy_destroy)
        monkeypatch.setattr(fs, "delete", spy_delete)

        app = await http_app(fs, HttpTransport(token_verifier=verifier(), allow_open=True, allow_anonymous=True))
        yield fs, app, destroy_calls, delete_calls
    finally:
        await fs.close()


@pytest.fixture
async def media_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    """VFS holding readable and hidden PNG and text files under ``none`` root posture."""
    assert len(PNG_1X1) == 68
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.write(path="/notes/pixel.png", data=PNG_1X1, parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/notes/a.md", content="hello\n", authority=SYSTEM)).success
        assert (await fs.write(path="/secret/hidden.png", data=PNG_1X1, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/notes", "alice", "read", authority=SYSTEM)).success
        assert (await fs.grant("/secret", "alice", "read", authority=SYSTEM)).success
        assert (await fs.grant("/notes", "bob", "read", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        yield fs
    finally:
        await fs.close()


@pytest.fixture
async def media_app(media_fs: AsyncVirtualFileSystem) -> Any:
    """HTTP ``/mcp`` app serving ``cli`` over ``media_fs``."""
    return await http_app(media_fs, HttpTransport(token_verifier=verifier(), tools="cli"))


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("false", 1),
        ("grep nomatch /notes/a.md", 1),
        ("exit 124", 124),
    ],
)
async def test_cli_nonzero_completion_keeps_is_error_false(cli_app: Any, line: str, code: int) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        reply = await sess.call_tool("cli", {"line": line})
    assert reply.is_error is False
    assert reply.structured_content is not None
    assert reply.structured_content["success"] is True
    assert reply.structured_content["exit_code"] == code
    assert isinstance(reply.content[0], mcp_types.TextContent)
    assert f"[exit status: {code}]" in reply.content[0].text
    for rev in ALL_REVISIONS:
        wire = mcp_types.methods.serialize_server_result(
            "tools/call", rev, reply.model_dump(by_alias=True, exclude_none=True)
        )
        assert wire["isError"] is False


async def test_cli_pipeline_with_missing_operand_reports_stage_statuses(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        pipe = await sess.call_tool("cli", {"line": "cat /notes/nope | wc -c"})
    assert pipe.is_error is False and pipe.structured_content is not None
    assert pipe.structured_content["exit_code"] == 0
    assert pipe.structured_content["statuses"] == [[1, 0]]


async def test_cli_syntax_error_returns_invalid_syntax(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        syn = await sess.call_tool("cli", {"line": "for x in a; do"})
    assert syn.is_error is True and syn.structured_content is not None
    assert syn.structured_content["success"] is False
    assert syn.structured_content["exit_code"] == 2
    assert syn.structured_content["errors"][0]["kind"] == "vfs.invalid.syntax"
    assert isinstance(syn.content[0], mcp_types.TextContent)
    assert "^" in syn.content[0].text


async def test_cli_unsupported_construct_returns_unsupported(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        unsup = await sess.call_tool("cli", {"line": "eval echo hi"})
    assert unsup.is_error is True and unsup.structured_content is not None
    assert unsup.structured_content["exit_code"] == 2
    assert unsup.structured_content["errors"][0]["kind"] == "vfs.unsupported"


async def test_cli_loop_prints_iteration_output(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        loop = await sess.call_tool("cli", {"line": "for i in 1 2 3; do echo $i; done"})
    assert loop.is_error is False and loop.structured_content is not None
    assert loop.structured_content["stdout"] == "1\n2\n3\n"


async def test_cli_starts_with_fresh_shell_state_per_call(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        first = await sess.call_tool("cli", {"line": "cd /notes && export X=1 && pwd"})
        second = await sess.call_tool("cli", {"line": 'pwd; echo "${X:-unset}"'})
    assert first.is_error is False and first.structured_content is not None
    assert first.structured_content["stdout"] == "/notes\n"
    assert second.is_error is False and second.structured_content is not None
    assert second.structured_content["stdout"] == "/\nunset\n"


async def test_cli_isolates_shell_state_across_identities(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    tok_bob = sign(lawful_claims(sub="bob"))
    async with cli_app.lifespan():
        async with _mcp_session(cli_app, token=tok_alice) as sess:
            first = await sess.call_tool("cli", {"line": "cd /notes && export X=1 && pwd"})
            assert first.is_error is False
        async with _mcp_session(cli_app, token=tok_bob) as sess:
            bob_res = await sess.call_tool("cli", {"line": 'pwd; echo "${X:-unset}"'})
    assert bob_res.is_error is False and bob_res.structured_content is not None
    assert bob_res.structured_content["stdout"] == "/\nunset\n"


async def test_cli_explicit_cwd_resolves_relative_paths(cli_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with cli_app.lifespan(), _mcp_session(cli_app, token=tok_alice) as sess:
        rel = await sess.call_tool("cli", {"line": "cat a.md", "cwd": "/notes"})
    assert rel.is_error is False and rel.structured_content is not None
    assert rel.structured_content["stdout"] == "hello world\n"


@pytest.mark.parametrize("authenticated", [True, False], ids=["authenticated", "anonymous"])
@pytest.mark.parametrize("cmd", ["destroy /keep.md", "c=destroy; $c /keep.md"], ids=["literal", "expanded"])
async def test_cli_destroy_command_exits_unrecognized(
    removal_env: tuple[AsyncVirtualFileSystem, Any, list[Any], list[Any]],
    authenticated: bool,
    cmd: str,
) -> None:
    fs, app, destroy_calls, _ = removal_env
    token = sign(lawful_claims(sub="alice")) if authenticated else None
    async with app.lifespan(), _mcp_session(app, token=token) as sess:
        res = await sess.call_tool("cli", {"line": cmd})
    assert res.is_error is False and res.structured_content is not None
    assert res.structured_content["exit_code"] == 127
    assert any(e["kind"] == "vfs.unrecognized" for e in res.structured_content["errors"])
    assert destroy_calls == []
    assert (await fs.stat("/keep.md", authority=SYSTEM)).success


@pytest.mark.parametrize("authenticated", [True, False], ids=["authenticated", "anonymous"])
async def test_cli_local_destroy_function_runs_without_kernel_dispatch(
    removal_env: tuple[AsyncVirtualFileSystem, Any, list[Any], list[Any]],
    authenticated: bool,
) -> None:
    _, app, destroy_calls, _ = removal_env
    token = sign(lawful_claims(sub="alice")) if authenticated else None
    async with app.lifespan(), _mcp_session(app, token=token) as sess:
        fn_res = await sess.call_tool("cli", {"line": "destroy() { echo local_fn; }; destroy"})
    assert fn_res.is_error is False and fn_res.structured_content is not None
    assert fn_res.structured_content["exit_code"] == 0
    assert fn_res.structured_content["stdout"] == "local_fn\n"
    assert destroy_calls == []


@pytest.mark.parametrize("authenticated", [True, False], ids=["authenticated", "anonymous"])
async def test_cli_endpoint_rejects_direct_destroy_tool_call(
    removal_env: tuple[AsyncVirtualFileSystem, Any, list[Any], list[Any]],
    authenticated: bool,
) -> None:
    _, app, destroy_calls, _ = removal_env
    token = sign(lawful_claims(sub="alice")) if authenticated else None
    async with app.lifespan(), _mcp_session(app, token=token) as sess:
        with pytest.raises(MCPError) as exc_info:
            await sess.call_tool("destroy", {"path": "/keep.md"})
    assert exc_info.value.code == -32602
    assert destroy_calls == []


async def test_cli_rm_soft_deletes_restorably_without_destroy(
    removal_env: tuple[AsyncVirtualFileSystem, Any, list[Any], list[Any]],
) -> None:
    fs, app, destroy_calls, delete_calls = removal_env
    tok_alice = sign(lawful_claims(sub="alice"))
    async with app.lifespan(), _mcp_session(app, token=tok_alice) as sess:
        rm_res = await sess.call_tool("cli", {"line": "rm /trashable.md"})
    assert rm_res.is_error is False and rm_res.structured_content is not None
    assert rm_res.structured_content["exit_code"] == 0
    assert destroy_calls == []
    assert len(delete_calls) == 1
    assert (await fs.stat("/keep.md", authority=SYSTEM)).success
    assert (await fs.restore("/trashable.md", authority=SYSTEM)).success
    assert (await fs.read("/trashable.md", authority=SYSTEM)).rows[0].content == "soft"


async def test_modern_stateless_tools_list_emits_private_zero_ttl_cache_hints(
    read_fs: AsyncVirtualFileSystem,
) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier()))
    async with app.lifespan(), mcp_http_client(app) as client:
        response = await client.post(
            "/mcp/verbs",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {},
                    }
                },
            },
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2026-07-28",
                "MCP-Method": "tools/list",
                "Authorization": f"Bearer {tok}",
            },
        )
    assert response.status_code == 200
    assert '"ttlMs":0' in response.text and '"cacheScope":"private"' in response.text


async def test_legacy_text_only_revision_omits_structured_content(read_fs: AsyncVirtualFileSystem) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier()))
    async with app.lifespan(), mcp_http_client(app) as client:
        r_init = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "legacy-client", "version": "1.0"},
                },
            },
            headers={"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {tok}"},
        )
        assert r_init.status_code == 200
        legacy_sid = r_init.headers["mcp-session-id"]
        r_call = await client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "cli", "arguments": {"line": "echo legacy"}},
            },
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Session-Id": legacy_sid,
                "MCP-Protocol-Version": "2025-03-26",
                "Authorization": f"Bearer {tok}",
            },
        )
    assert r_call.status_code == 200
    assert "structuredContent" not in r_call.text
    assert "legacy" in r_call.text


@pytest.mark.slow
async def test_ten_thousand_file_ls_paginates_with_elided_count(read_fs: AsyncVirtualFileSystem) -> None:
    entries = [Entry(path=Path(f"/bulk/f{i:05d}.txt"), content="x") for i in range(10_000)]
    assert (await read_fs.write(entries=entries, parents=True, authority=SYSTEM)).success
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier()))
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
        page1 = await sess.call_tool("ls", {"path": "/bulk"})
        assert page1.is_error is False and page1.structured_content is not None
        rows1 = page1.structured_content["rows"]
        assert 0 < len(rows1) < 10_000
        next_after = page1.structured_content.get("next_after")
        assert isinstance(next_after, str) and next_after == rows1[-1]["path"]
        elided_errs = [e for e in page1.structured_content["errors"] if (e.get("data") or {}).get("vfs.elided")]
        assert len(elided_errs) == 1
        assert elided_errs[0]["data"]["vfs.elided"]["rows"] == 10_000 - len(rows1)

        page2 = await sess.call_tool("ls", {"path": "/bulk", "after": next_after})
    assert page2.is_error is False and page2.structured_content is not None
    rows2 = page2.structured_content["rows"]
    assert len(rows2) > 0
    assert rows2[0]["path"] > next_after


async def test_cli_cat_image_returns_inline_image_with_placeholder(media_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with media_app.lifespan(), _mcp_session(media_app, token=tok_alice) as sess:
        shown = await sess.call_tool("cli", {"line": "cat pixel.png", "cwd": "/notes"})
    assert shown.is_error is False and shown.structured_content is not None
    placeholder = "[binary /notes/pixel.png image/png 68B v1]"
    assert shown.structured_content["stdout"] == f"{placeholder}\n"
    assert "rows" not in shown.structured_content
    assert isinstance(shown.content[0], mcp_types.TextContent)
    assert placeholder in shown.content[0].text
    images = [block for block in shown.content if isinstance(block, mcp_types.ImageContent)]
    assert len(images) == 1
    assert images[0].mime_type == "image/png"
    assert base64.b64decode(images[0].data, validate=True) == PNG_1X1
    assert images[0].meta == {"dev.vfs/path": "/notes/pixel.png", "dev.vfs/version": 1}


async def test_cli_piped_image_emits_bytes_without_image_block(media_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with media_app.lifespan(), _mcp_session(media_app, token=tok_alice) as sess:
        piped = await sess.call_tool("cli", {"line": "cat pixel.png | wc -c", "cwd": "/notes"})
    assert piped.is_error is False and piped.structured_content is not None
    assert piped.structured_content["stdout"].strip() == "68"
    assert len(piped.content) == 1 and isinstance(piped.content[0], mcp_types.TextContent)


async def test_cli_cat_text_file_emits_no_image_block(media_app: Any) -> None:
    tok_alice = sign(lawful_claims(sub="alice"))
    async with media_app.lifespan(), _mcp_session(media_app, token=tok_alice) as sess:
        txt = await sess.call_tool("cli", {"line": "cat a.md", "cwd": "/notes"})
    assert txt.is_error is False and txt.structured_content is not None
    assert txt.structured_content["stdout"] == "hello\n"
    assert len(txt.content) == 1 and isinstance(txt.content[0], mcp_types.TextContent)


async def test_cli_hidden_image_matches_missing_path_response(media_app: Any) -> None:
    tok_bob = sign(lawful_claims(sub="bob"))
    async with media_app.lifespan(), _mcp_session(media_app, token=tok_bob) as sess:
        hidden = await sess.call_tool("cli", {"line": "cat /secret/hidden.png"})
        missing = await sess.call_tool("cli", {"line": "cat /secret/absent.png"})
    assert hidden.is_error == missing.is_error is False
    assert len(hidden.content) == len(missing.content) == 1
    assert isinstance(hidden.content[0], mcp_types.TextContent)
    assert isinstance(missing.content[0], mcp_types.TextContent)
    assert hidden.content[0].text.replace("hidden.png", "X") == missing.content[0].text.replace("absent.png", "X")
    assert "image/png" not in hidden.content[0].text and "68B" not in hidden.content[0].text
    assert hidden.structured_content is not None and missing.structured_content is not None
    norm_hidden = {
        k: (v.replace("hidden.png", "X") if isinstance(v, str) else v)
        for k, v in hidden.structured_content.items()
        if k not in ("fuel_used", "errors")
    }
    norm_missing = {
        k: (v.replace("absent.png", "X") if isinstance(v, str) else v)
        for k, v in missing.structured_content.items()
        if k not in ("fuel_used", "errors")
    }
    assert norm_hidden == norm_missing
    assert [e["kind"] for e in hidden.structured_content["errors"]] == [
        e["kind"] for e in missing.structured_content["errors"]
    ]


@pytest.mark.parametrize("rev", ALL_REVISIONS)
async def test_cli_image_inline_at_exact_budget_across_revisions(
    media_fs: AsyncVirtualFileSystem,
    rev: Revision,
) -> None:
    res = await call_cli(
        media_fs,
        {"line": "cat pixel.png", "cwd": "/notes"},
        authority=ALICE_AUTH,
        revision=rev,
        budgets=WireBudgets(media_block_bytes=68, media_bytes=68),
    )
    mcp_types.methods.serialize_server_result("tools/call", rev, res.model_dump(by_alias=True, exclude_none=True))
    imgs = [block for block in res.content if isinstance(block, mcp_types.ImageContent)]
    assert len(imgs) == 1 and base64.b64decode(imgs[0].data, validate=True) == PNG_1X1
    if rev in STRUCTURED_REVISIONS:
        assert imgs[0].meta == {"dev.vfs/path": "/notes/pixel.png", "dev.vfs/version": 1}
        assert res.structured_content is not None
    else:
        assert imgs[0].meta is None
        assert res.structured_content is None


@pytest.mark.parametrize("rev", ALL_REVISIONS)
async def test_cli_image_over_budget_falls_back_to_placeholder(
    media_fs: AsyncVirtualFileSystem,
    rev: Revision,
) -> None:
    res = await call_cli(
        media_fs,
        {"line": "cat pixel.png", "cwd": "/notes"},
        authority=ALICE_AUTH,
        revision=rev,
        budgets=WireBudgets(media_block_bytes=67, media_bytes=67),
    )
    mcp_types.methods.serialize_server_result("tools/call", rev, res.model_dump(by_alias=True, exclude_none=True))
    assert not any(isinstance(block, mcp_types.ImageContent) for block in res.content)
    assert not any(isinstance(block, mcp_types.ResourceLink) for block in res.content)
    assert isinstance(res.content[0], mcp_types.TextContent)
    assert "[binary /notes/pixel.png image/png 68B v1]" in res.content[0].text


@pytest.mark.parametrize("rev", ALL_REVISIONS)
async def test_cli_zero_media_blocks_omits_image(media_fs: AsyncVirtualFileSystem, rev: Revision) -> None:
    res = await call_cli(
        media_fs,
        {"line": "cat pixel.png", "cwd": "/notes"},
        authority=ALICE_AUTH,
        revision=rev,
        budgets=WireBudgets(media_blocks=0),
    )
    assert not any(isinstance(block, mcp_types.ImageContent) for block in res.content)


@pytest.mark.parametrize("rev", ALL_REVISIONS)
async def test_cli_truncated_text_before_placeholder_omits_image(
    media_fs: AsyncVirtualFileSystem,
    rev: Revision,
) -> None:
    res = await call_cli(
        media_fs,
        {"line": f"echo {'x' * 300}; cat pixel.png", "cwd": "/notes"},
        authority=ALICE_AUTH,
        revision=rev,
        budgets=WireBudgets(text=100),
    )
    assert len(res.content) == 1 and isinstance(res.content[0], mcp_types.TextContent)


@pytest.mark.parametrize("rev", ALL_REVISIONS)
async def test_cli_unauthorized_image_emits_no_image_block_across_revisions(
    media_fs: AsyncVirtualFileSystem,
    rev: Revision,
) -> None:
    res = await call_cli(media_fs, {"line": "cat /secret/hidden.png"}, authority=BOB_AUTH, revision=rev)
    assert len(res.content) == 1 and isinstance(res.content[0], mcp_types.TextContent)
