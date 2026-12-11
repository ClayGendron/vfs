"""End-to-end MCP wire tests for ``cli``, D57 permanent-removal pin, revisions, and 10k listings."""

from __future__ import annotations

import contextlib
from typing import Any

import httpx2
import mcp_types
import mcp_types.methods
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority
from vfs.mcp.adapter import DEFAULT_BUDGETS, STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS
from vfs.mcp.serve import _build_http_app, _MutationTracker
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()


@contextlib.asynccontextmanager
async def _http_client(app: Any, *, headers: dict[str, str] | None = None) -> Any:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport,
        base_url="http://127.0.0.1:8000",
        headers=headers or {},
    ) as client:
        yield client


async def test_cli_state_authority_and_verdict() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/notes/a.md", content="hello world\n", parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/", "bob", "read", authority=SYSTEM)).success

        tok_alice = sign(lawful_claims(sub="alice"))
        tok_bob = sign(lawful_claims(sub="bob"))
        app = _build_http_app(
            fs,
            selection="cli",
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )

        async with app.inner.router.lifespan_context(app.inner):
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok_alice}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()

                # Non-zero normal completions keep is_error=False with [exit status: N].
                for line, code in (
                    ("false", 1),
                    ("grep nomatch /notes/a.md", 1),
                    ("exit 124", 124),
                ):
                    reply = await sess.call_tool("cli", {"line": line})
                    assert reply.is_error is False
                    assert reply.structured_content is not None
                    assert reply.structured_content["success"] is True
                    assert reply.structured_content["exit_code"] == code
                    assert isinstance(reply.content[0], mcp_types.TextContent)
                    assert f"[exit status: {code}]" in reply.content[0].text
                    for rev in sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS):
                        wire = mcp_types.methods.serialize_server_result(
                            "tools/call", rev, reply.model_dump(by_alias=True, exclude_none=True)
                        )
                        assert wire["isError"] is False

                # Pipeline with missing operand keeps is_error=False and warning evidence.
                pipe = await sess.call_tool("cli", {"line": "cat /notes/nope | wc -c"})
                assert pipe.is_error is False and pipe.structured_content is not None
                assert pipe.structured_content["exit_code"] == 0
                assert pipe.structured_content["statuses"] == [[1, 0]]

                # Syntax error -> is_error=True, exit_code=2, vfs.invalid.syntax, caret lines present.
                syn = await sess.call_tool("cli", {"line": "for x in a; do"})
                assert syn.is_error is True and syn.structured_content is not None
                assert syn.structured_content["success"] is False
                assert syn.structured_content["exit_code"] == 2
                assert syn.structured_content["errors"][0]["kind"] == "vfs.invalid.syntax"
                assert isinstance(syn.content[0], mcp_types.TextContent)
                assert "^" in syn.content[0].text

                # Refused construct -> is_error=True, exit_code=2, vfs.unsupported.
                unsup = await sess.call_tool("cli", {"line": "eval echo hi"})
                assert unsup.is_error is True and unsup.structured_content is not None
                assert unsup.structured_content["exit_code"] == 2
                assert unsup.structured_content["errors"][0]["kind"] == "vfs.unsupported"

                # Loop runs and prints expected output.
                loop = await sess.call_tool("cli", {"line": "for i in 1 2 3; do echo $i; done"})
                assert loop.is_error is False and loop.structured_content is not None
                assert loop.structured_content["stdout"] == "1\n2\n3\n"

                # Fresh per-call shell state (no session): cd && export do not leak to the next call.
                first = await sess.call_tool("cli", {"line": "cd /notes && export X=1 && pwd"})
                assert first.is_error is False and first.structured_content is not None
                assert first.structured_content["stdout"] == "/notes\n"

                second = await sess.call_tool("cli", {"line": 'pwd; echo "${X:-unset}"'})
                assert second.is_error is False and second.structured_content is not None
                assert second.structured_content["stdout"] == "/\nunset\n"

                # Explicit cwd resolves relative operands.
                rel = await sess.call_tool("cli", {"line": "cat a.md", "cwd": "/notes"})
                assert rel.is_error is False and rel.structured_content is not None
                assert rel.structured_content["stdout"] == "hello world\n"

            # Another identity also starts fresh.
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok_bob}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                bob_res = await sess.call_tool("cli", {"line": 'pwd; echo "${X:-unset}"'})
                assert bob_res.is_error is False and bob_res.structured_content is not None
                assert bob_res.structured_content["stdout"] == "/\nunset\n"
    finally:
        await fs.close()


async def test_cli_never_dispatches_permanent_removal(monkeypatch: pytest.MonkeyPatch) -> None:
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

        tok_alice = sign(lawful_claims(sub="alice"))
        app = _build_http_app(
            fs,
            selection=None,
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=True,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )

        async with app.inner.router.lifespan_context(app.inner):
            for headers in ({"Authorization": f"Bearer {tok_alice}"}, {}):
                async with (
                    _http_client(app, headers=headers) as hc,
                    streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                    ClientSession(read_s, write_s) as sess,
                ):
                    await sess.initialize()
                    # Literal and variable-expanded destroy both exit 127 with vfs.unrecognized.
                    for cmd in ("destroy /keep.md", "c=destroy; $c /keep.md"):
                        res = await sess.call_tool("cli", {"line": cmd})
                        assert res.is_error is False and res.structured_content is not None
                        assert res.structured_content["exit_code"] == 127
                        assert any(e["kind"] == "vfs.unrecognized" for e in res.structured_content["errors"])

                    # Local shell function named destroy runs ordinary shell code with zero kernel destroy calls.
                    fn_res = await sess.call_tool("cli", {"line": "destroy() { echo local_fn; }; destroy"})
                    assert fn_res.is_error is False and fn_res.structured_content is not None
                    assert fn_res.structured_content["exit_code"] == 0
                    assert fn_res.structured_content["stdout"] == "local_fn\n"

                    # Direct MCP tool call to destroy is rejected with -32602.
                    with pytest.raises(MCPError) as exc_info:
                        await sess.call_tool("destroy", {"path": "/keep.md"})
                    assert exc_info.value.code == -32602

            # rm routes to delete (once), zero destroy calls, and remains restorable via restore!
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok_alice}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                rm_res = await sess.call_tool("cli", {"line": "rm /trashable.md"})
                assert rm_res.is_error is False and rm_res.structured_content is not None
                assert rm_res.structured_content["exit_code"] == 0

        assert destroy_calls == []
        assert len(delete_calls) == 1
        assert (await fs.stat("/keep.md", authority=SYSTEM)).success
        assert (await fs.restore("/trashable.md", authority=SYSTEM)).success
        assert (await fs.read("/trashable.md", authority=SYSTEM)).rows[0].content == "soft"
    finally:
        await fs.close()


@pytest.mark.slow
async def test_protocol_revisions_and_ten_thousand_file_listing() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        entries = [Entry(path=Path(f"/bulk/f{i:05d}.txt"), content="x") for i in range(10_000)]
        assert (await fs.write(entries=entries, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

        tok = sign(lawful_claims(sub="alice"))
        app = _build_http_app(
            fs,
            selection=None,
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )

        async with app.inner.router.lifespan_context(app.inner), _http_client(app) as client:
            # 1. Modern stateless 2026-07-28 request on /mcp/verbs and /mcp.
            r_modern = await client.post(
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
            assert r_modern.status_code == 200
            body_text = r_modern.text
            assert '"ttlMs":0' in body_text and '"cacheScope":"private"' in body_text

            # 2. Legacy 2025-03-26 negotiation (text-only revision omits structuredContent).
            r_init_legacy = await client.post(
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
            assert r_init_legacy.status_code == 200
            legacy_sid = r_init_legacy.headers["mcp-session-id"]
            r_legacy_call = await client.post(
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
            assert r_legacy_call.status_code == 200
            assert "structuredContent" not in r_legacy_call.text
            assert "legacy" in r_legacy_call.text

            # 3. 10,000-file ls page over /mcp/verbs carries lockstep rows, exact vfs.elided, and resumable next_after.
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                page1 = await sess.call_tool("ls", {"path": "/bulk"})
                assert page1.is_error is False and page1.structured_content is not None
                rows1 = page1.structured_content["rows"]
                assert len(rows1) > 0 and len(rows1) < 10_000
                next_after = page1.structured_content.get("next_after")
                assert isinstance(next_after, str) and next_after == rows1[-1]["path"]
                elided_errs = [e for e in page1.structured_content["errors"] if (e.get("data") or {}).get("vfs.elided")]
                assert len(elided_errs) == 1
                assert elided_errs[0]["data"]["vfs.elided"]["rows"] == 10_000 - len(rows1)

                # Resume from next_after and verify strict monotonic continuation with zero overlap.
                page2 = await sess.call_tool("ls", {"path": "/bulk", "after": next_after})
                assert page2.is_error is False and page2.structured_content is not None
                rows2 = page2.structured_content["rows"]
                assert len(rows2) > 0
                assert rows2[0]["path"] > next_after
    finally:
        await fs.close()
