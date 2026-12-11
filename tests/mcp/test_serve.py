"""Tests for ``vfs.mcp.serve``: startup validation, posture inventory, HTTP auth, endpoints, tenants, shielding."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import json
import logging
import socket
import sys
from typing import TYPE_CHECKING, Any, cast

import anyio
import httpx2
import mcp_types
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from mcp.shared.message import SessionMessage

from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import ATTEST_MEMBERS_SCOPE, MAX_SUBJECTS, Authority, Principal
from vfs.mcp import serve
from vfs.mcp.adapter import DEFAULT_BUDGETS
from vfs.mcp.serve import (
    ATTEST_MEMBERS_META_KEY,
    MCP_DEFAULT_ACTOR,
    RequestAuth,
    _build_cli_server,
    _build_http_app,
    _build_verbs_server,
    _MutationTracker,
    _resolve_stdio_authority,
)
from vfs.models import EntryRow
from vfs.ops import DEVELOPER_OPS
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Rows, Run, classified, refused
from vfs.storage.backends.database.dialects import GENERIC

if TYPE_CHECKING:
    from collections.abc import Mapping

SYSTEM = Authority.system()
ALICE_USER = Principal("alice", kind="user")
ALICE = Authority.of(ALICE_USER)
SVC_ACTOR = Principal("service:custom-cli", kind="service")


class _StubStorage:
    name = "stub"
    description = "Minimal read-only grantless storage"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("read", classified(ErrorKind.not_found))

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=[])


class _UnverifiedGrantsStorage(_StubStorage):
    name = "unverified"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree", "grants", "grant", "revoke", "set_posture"})


class _ExecStorage(_StubStorage):
    name = "execable"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree", "exec"})

    async def exec(self, **_kwargs: Any) -> Run:
        return Run(ops=("exec",), stdout="ok\n", exit_code=0)


class _BrokenOpenPosturesStorage(_UnverifiedGrantsStorage):
    name = "broken"

    async def open_postures(self) -> list[tuple[Path, Any]]:
        raise OSError("db connection lost")


class _MutatingOpenPosturesStorage(_UnverifiedGrantsStorage):
    name = "mutating"

    def __init__(self, fs: AsyncVirtualFileSystem) -> None:
        self._fs = fs

    async def open_postures(self) -> list[tuple[Path, Any]]:
        await self._fs.add_mount(_StubStorage(), "/race", authority=SYSTEM)
        return []


class _CallbackVerifier:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[str] = []

    async def verify_token(self, token: str) -> Mapping[str, object] | ResultError:
        self.calls.append(token)
        return await self._handler(token)


@contextlib.asynccontextmanager
async def _http_client(app: Any, *, headers: dict[str, str] | None = None) -> Any:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport,
        base_url="http://127.0.0.1:8000",
        headers=headers or {},
    ) as client:
        yield client


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _read_fs() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    return fs


async def test_startup_validates_before_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    storage_calls: list[str] = []
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    orig_open = storage.open_postures

    async def spy_open() -> Any:
        storage_calls.append("open_postures")
        return await orig_open()

    monkeypatch.setattr(storage, "open_postures", spy_open)
    tok_verifier = verifier()
    serve_any: Any = serve
    try:
        # Bad fs type.
        with pytest.raises(ValueError, match="AsyncVirtualFileSystem"):
            await serve_any("not-a-fs", transport="stdio", authority=ALICE)

        # System default_authority refused on BOTH transports even with allow_open=True.
        sys_fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM)
        try:
            for allow_open in (False, True):
                with pytest.raises(ValueError, match="default_authority"):
                    await serve(sys_fs, transport="stdio", authority=ALICE, allow_open=allow_open)
                with pytest.raises(ValueError, match="default_authority"):
                    await serve(sys_fs, transport="http", token_verifier=tok_verifier, allow_open=allow_open)
        finally:
            await sys_fs.close()

        # Non-system default_authority is allowed (validates cleanly and proceeds to later transport check).
        non_sys_fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=ALICE)
        try:
            with pytest.raises(ValueError, match="transport"):
                await serve_any(non_sys_fs, transport="ws", authority=ALICE)
        finally:
            await non_sys_fs.close()

        # Bad bool / budgets / transport.
        with pytest.raises(ValueError, match="allow_open"):
            await serve_any(fs, transport="stdio", authority=ALICE, allow_open=1)
        with pytest.raises(ValueError, match="allow_anonymous"):
            await serve_any(fs, transport="http", token_verifier=tok_verifier, allow_anonymous="yes")
        with pytest.raises(ValueError, match="budgets"):
            await serve_any(fs, transport="stdio", authority=ALICE, budgets={})

        # Stdio validation rules.
        with pytest.raises(ValueError, match="Authority"):
            await serve(fs, transport="stdio")
        with pytest.raises(ValueError, match="system"):
            await serve(fs, transport="stdio", authority=SYSTEM)
        with pytest.raises(ValueError, match="token_verifier"):
            await serve(fs, transport="stdio", authority=ALICE, token_verifier=tok_verifier)
        with pytest.raises(ValueError, match="allow_anonymous"):
            await serve(fs, transport="stdio", authority=ALICE, allow_anonymous=True)
        with pytest.raises(ValueError, match="actor_for_client"):
            await serve(fs, transport="stdio", authority=ALICE, actor_for_client=lambda c: c)
        bad_stdio_auth = Authority.on_behalf_of({ALICE_USER}, actor=Principal("bob", kind="user"))
        with pytest.raises(ValueError, match="service actor"):
            await serve(fs, transport="stdio", authority=bad_stdio_auth)

        # HTTP validation rules.
        with pytest.raises(ValueError, match="TokenVerifier"):
            await serve(fs, transport="http")
        with pytest.raises(ValueError, match="authority"):
            await serve(fs, transport="http", token_verifier=tok_verifier, authority=ALICE)
        with pytest.raises(ValueError, match="host"):
            await serve(fs, transport="http", token_verifier=tok_verifier, host="   ")
        for bad_port in (-1, 65536, True, "8000"):
            with pytest.raises(ValueError, match="port"):
                await serve_any(fs, transport="http", token_verifier=tok_verifier, port=bad_port)
        with pytest.raises(ValueError, match="actor_for_client"):
            await serve_any(fs, transport="http", token_verifier=tok_verifier, actor_for_client=123)

        # tools validation rules (never iterate bare strings as characters; refuse cli+verbs on stdio).
        for bad_tools in ("read", "", b"cli", [123], 42):
            with pytest.raises(ValueError, match="tools"):
                await serve_any(fs, transport="http", token_verifier=tok_verifier, tools=bad_tools)
        with pytest.raises(ValueError, match="tools"):
            await serve(fs, transport="stdio", authority=ALICE, tools={"cli", "read"})

        assert storage_calls == [], "configuration validation must precede any storage inspection"
    finally:
        await fs.close()

    # Closed router is refused with ValueError.
    with pytest.raises(ValueError, match="closed"):
        await serve(fs, transport="stdio", authority=ALICE)


async def test_posture_inventory_lists_every_open_binding(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs = await _read_fs()
    try:
        assert (await fs.set_posture("/nested", "add", authority=SYSTEM)).success
        assert (await fs.set_posture("/contrib", "contribute", authority=SYSTEM)).success
        assert (await fs.set_posture("/rw", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/named", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/grouped", "group:eng", "read_write", authority=SYSTEM)).success

        closed_sub = InMemoryStorage()
        await fs.add_mount(closed_sub, "/closed", posture="none", authority=SYSTEM)
        open_sub = InMemoryStorage()
        await fs.add_mount(open_sub, "/sub", posture="read", authority=SYSTEM)
        assert (await fs.set_posture("/sub/drop", "add", authority=SYSTEM)).success
        await fs.add_mount(_StubStorage(), "/grantless", authority=SYSTEM)
        await fs.add_mount(_UnverifiedGrantsStorage(), "/unverified", authority=SYSTEM)

        # Without allow_open: one ValueError listing every open binding and rebased prefix in deterministic order.
        with pytest.raises(ValueError) as exc_info:
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        msg = str(exc_info.value)
        for expected in (
            "/contrib=contribute",
            "/nested=add",
            "/rw=read_write",
            "/grantless",
            "/sub/drop=add",
            "/unverified",
        ):
            assert expected in msg
        assert "/closed" not in msg
        assert "/named" not in msg and "/grouped" not in msg

        # With allow_open=True: exactly one WARNING on logger vfs.mcp per open binding (4 open, 0 for /closed).
        async def noop_http(*_a: Any, **_kw: Any) -> None:
            return None

        monkeypatch.setattr(sys.modules["vfs.mcp.serve"], "_serve_http", noop_http)
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=True)
        warnings = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.WARNING]
        assert len(warnings) == 4
        assert not any("/closed" in w for w in warnings)
    finally:
        await fs.close()

    # Failed inspector raises RuntimeError even when allow_open=True.
    broken_fs = await _read_fs()
    try:
        await broken_fs.add_mount(_BrokenOpenPosturesStorage(), "/broken", authority=SYSTEM)
        with pytest.raises(RuntimeError, match="/broken"):
            await serve(broken_fs, transport="http", token_verifier=verifier(), allow_open=True)
    finally:
        await broken_fs.close()

    # Topology mutation mid-inspection raises RuntimeError even when allow_open=True.
    race_fs = await _read_fs()
    try:
        await race_fs.add_mount(_MutatingOpenPosturesStorage(race_fs), "/mut", authority=SYSTEM)
        with pytest.raises(RuntimeError, match="topology changed"):
            await serve(race_fs, transport="http", token_verifier=verifier(), allow_open=True)
    finally:
        await race_fs.close()


async def test_http_auth_actor_derivation_and_anonymous_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _read_fs()
    try:
        assert (await fs.write(path="/open.md", content="hello", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.grant("/", "bob", "read", authority=SYSTEM)).success
        assert (await fs.grant("/", "svc-bot", "read", authority=SYSTEM)).success

        seen_authorities: list[Authority] = []
        orig_call_storage = fs._call_storage

        async def spy_call_storage(mount: Any, op: Any, answer: Any, *, authority: Any = None, **kwargs: Any) -> Any:
            assert authority is not None and not authority.is_system
            seen_authorities.append(authority)
            return await orig_call_storage(mount, op, answer, authority=authority, **kwargs)

        monkeypatch.setattr(fs, "_call_storage", spy_call_storage)

        async def handle_token(tok: str) -> Any:
            if tok == "tok-alice-default":
                return {"sub": "alice"}
            if tok == "tok-alice-client":
                return {"sub": "alice", "client_id": "ide-ext"}
            if tok == "tok-alice-act":
                return {"sub": "alice", "act": {"sub": "service:delegated", "kind": "service"}}
            if tok == "tok-svc-direct":
                return {"sub": "svc-bot", "kind": "service", "scope": "vfs:attest"}
            if tok == "tok-bad-sub":
                return {"sub": "system"}
            if tok == "tok-bad-cid":
                return {"sub": "alice", "client_id": "group:evil"}
            if tok == "tok-mapper-boom":
                return {"sub": "alice", "client_id": "boom"}
            if tok == "tok-mapper-reserved":
                return {"sub": "alice", "client_id": "badmap"}
            if tok == "tok-verifier-boom":
                raise RuntimeError("secret-db-password")
            if tok == "tok-verifier-nonmap":
                return "not-a-mapping"
            return classified(ErrorKind.unauthenticated)

        def map_client(cid: str) -> str:
            if cid == "boom":
                raise RuntimeError("mapper-secret")
            if cid == "badmap":
                return "system"
            return f"service:mapped:{cid}"

        cb_verifier = _CallbackVerifier(handle_token)
        app = _build_http_app(
            fs,
            selection=None,
            token_verifier=cb_verifier,
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=map_client,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )

        rpc_body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        base_headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28"}

        async with app.inner.router.lifespan_context(app.inner), _http_client(app) as client:
            # Missing Authorization header -> 401 + WWW-Authenticate: Bearer, 0 verifier calls, 0 storage calls.
            r_missing = await client.post("/mcp/verbs", json=rpc_body, headers=base_headers)
            assert r_missing.status_code == 401
            assert r_missing.headers["www-authenticate"] == "Bearer"
            assert r_missing.json()["error"]["kind"] == "vfs.unauthenticated"
            assert cb_verifier.calls == []

            # Malformed Bearer headers -> 401 without calling verifier.
            for bad_auth in ("Basic abc", "Bearer", "Bearer ", "Bearer a b", "Bearer  tok", "Bearer tok\t1"):
                r_bad = await client.post(
                    "/mcp/verbs", json=rpc_body, headers={**base_headers, "Authorization": bad_auth}
                )
                assert r_bad.status_code == 401 and r_bad.headers["www-authenticate"] == "Bearer"
            assert cb_verifier.calls == []

            # Duplicate Authorization headers -> 401 without calling verifier.
            r_dup = await client.post(
                "/mcp/verbs",
                json=rpc_body,
                headers=[
                    *list(base_headers.items()),
                    ("Authorization", "Bearer tok-alice-default"),
                    ("Authorization", "Bearer tok-alice-client"),
                ],
            )
            assert r_dup.status_code == 401 and cb_verifier.calls == []

            # Rejected token -> 401, verifier called once.
            r_rej = await client.post(
                "/mcp/verbs", json=rpc_body, headers={**base_headers, "Authorization": "Bearer unknown-tok"}
            )
            assert r_rej.status_code == 401 and cb_verifier.calls == ["unknown-tok"]

            # Reserved sub / reserved client_id -> 400 vfs.invalid.
            for tok in ("tok-bad-sub", "tok-bad-cid"):
                r_inv = await client.post(
                    "/mcp/verbs", json=rpc_body, headers={**base_headers, "Authorization": f"Bearer {tok}"}
                )
                assert r_inv.status_code == 400 and r_inv.json()["error"]["kind"] == "vfs.invalid"

            # Verifier exception / mapper exception / reserved mapped id -> 500 generic without leaking secrets.
            for tok in ("tok-verifier-boom", "tok-verifier-nonmap", "tok-mapper-boom", "tok-mapper-reserved"):
                r_err = await client.post(
                    "/mcp/verbs", json=rpc_body, headers={**base_headers, "Authorization": f"Bearer {tok}"}
                )
                assert r_err.status_code == 500
                text = r_err.text
                assert "secret" not in text and "system" not in text and tok not in text

            assert seen_authorities == [], "rejected HTTP auth requests must never touch storage"

            # Interleaved identities on the SAME legacy HTTP session (2025-11-25) isolate per-request authority.
            legacy_init = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "spoofed-client", "version": "1.0"},
                },
            }
            r_init = await client.post(
                "/mcp/verbs",
                json=legacy_init,
                headers={"Accept": "application/json, text/event-stream", "Authorization": "Bearer tok-alice-default"},
            )
            assert r_init.status_code == 200
            session_id = r_init.headers["mcp-session-id"]
            r_notif = await client.post(
                "/mcp/verbs",
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                headers={
                    "Accept": "application/json, text/event-stream",
                    "MCP-Session-Id": session_id,
                    "MCP-Protocol-Version": "2025-11-25",
                    "Authorization": "Bearer tok-alice-default",
                },
            )
            assert r_notif.status_code == 202

            tokens_and_expected = [
                ("tok-alice-default", ("alice",), MCP_DEFAULT_ACTOR, "edge"),
                ("tok-alice-client", ("alice",), Principal("service:mapped:ide-ext", kind="service"), "edge"),
                ("tok-alice-act", ("alice",), Principal("service:delegated", kind="service"), "edge"),
                (
                    "tok-svc-direct",
                    ("svc-bot",),
                    Principal("svc-bot", kind="service", scopes=frozenset({"vfs:attest"})),
                    "edge",
                ),
            ]
            for idx, (tok, exp_subs, exp_actor, exp_prov) in enumerate(tokens_and_expected, start=10):
                seen_authorities.clear()
                r_call = await client.post(
                    "/mcp/verbs",
                    json={
                        "jsonrpc": "2.0",
                        "id": idx,
                        "method": "tools/call",
                        "params": {"name": "stat", "arguments": {"path": "/open.md"}},
                    },
                    headers={
                        "Accept": "application/json, text/event-stream",
                        "MCP-Session-Id": session_id,
                        "MCP-Protocol-Version": "2025-11-25",
                        "Authorization": f"Bearer {tok}",
                    },
                )
                assert r_call.status_code == 200
                assert len(seen_authorities) == 1
                got = seen_authorities[0]
                assert got.subject_names == exp_subs
                assert got.actor == exp_actor
                assert got.provenance == exp_prov
                if exp_subs == ("alice",):
                    assert got.actor != Principal("alice")

            # Missing header on an existing legacy session still gets 401 (session never vouches for auth!).
            r_unauth_sess = await client.post(
                "/mcp/verbs",
                json={"jsonrpc": "2.0", "id": 99, "method": "tools/list", "params": {}},
                headers={
                    "Accept": "application/json, text/event-stream",
                    "MCP-Session-Id": session_id,
                    "MCP-Protocol-Version": "2025-11-25",
                },
            )
            assert r_unauth_sess.status_code == 401

        # Anonymous gate: allow_anonymous=True admits absent header as Authority.anonymous(), still rejects dup/bad.
        anon_app = _build_http_app(
            fs,
            selection=None,
            token_verifier=cb_verifier,
            host="127.0.0.1",
            allow_anonymous=True,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        async with anon_app.inner.router.lifespan_context(anon_app.inner), _http_client(anon_app) as client:
            seen_authorities.clear()
            r_anon = await client.post(
                "/mcp/verbs",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "stat",
                        "arguments": {"path": "/open.md"},
                        "_meta": {
                            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                            "io.modelcontextprotocol/clientCapabilities": {},
                        },
                    },
                },
                headers={**base_headers, "MCP-Method": "tools/call", "MCP-Name": "stat"},
            )
            assert r_anon.status_code == 200
            assert seen_authorities == [Authority.anonymous()]

            r_dup_anon = await client.post(
                "/mcp/verbs",
                json=rpc_body,
                headers=[
                    *list(base_headers.items()),
                    ("Authorization", "Bearer tok-alice-default"),
                    ("Authorization", "Bearer tok-alice-default"),
                ],
            )
            assert r_dup_anon.status_code == 401
    finally:
        await fs.close()


async def test_wire_rights_do_not_leak_across_tenants() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (
            await fs.write(path="/shared/public.md", content="common alpha", parents=True, authority=SYSTEM)
        ).success
        assert (await fs.write(path="/a/doc.md", content="alpha tenant_a", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/a/other.md", content="beta", parents=True, authority=SYSTEM)).success
        assert (
            await fs.mkedge(source="/a/doc.md", target="/a/other.md", edge_type="relates_to", authority=SYSTEM)
        ).success
        assert (await fs.grant("/a", "tenant-a", "read", authority=SYSTEM)).success
        assert (await fs.grant("/shared", "tenant-a", "read", authority=SYSTEM)).success
        assert (await fs.set_posture("/shared", "read", authority=SYSTEM)).success
        assert (await storage.rebuild()).success

        tok_a = sign(lawful_claims(sub="tenant-a"))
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

        async def snapshot_tenant_a() -> dict[str, Any]:
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok_a}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                ls_r = await sess.call_tool("ls", {"path": "/"})
                grep_r = await sess.call_tool("grep", {"pattern": "alpha"})
                search_r = await sess.call_tool("search", {"query": "alpha"})
                trav_r = await sess.call_tool("traverse", {"path": "/a/doc.md", "method": "outbound"})
                read_secret = await sess.call_tool("read", {"path": "/b/secret.md"})
                read_missing = await sess.call_tool("read", {"path": "/missing/nope.md"})
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok_a}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                cli_r = await sess.call_tool("cli", {"line": "ls /"})
            return {
                "ls": json.dumps(ls_r.structured_content, sort_keys=True),
                "grep": json.dumps(grep_r.structured_content, sort_keys=True),
                "search": json.dumps(search_r.structured_content, sort_keys=True),
                "traverse": json.dumps(trav_r.structured_content, sort_keys=True),
                "cli": json.dumps(cli_r.structured_content, sort_keys=True),
                "read_secret": json.dumps(read_secret.structured_content, sort_keys=True),
                "read_missing": json.dumps(read_missing.structured_content, sort_keys=True),
            }

        async with app.inner.router.lifespan_context(app.inner):
            before = await snapshot_tenant_a()

            assert (
                await fs.write(path="/b/secret.md", content="alpha secret_b", parents=True, authority=SYSTEM)
            ).success
            assert (await fs.write(path="/b/extra.md", content="alpha extra", parents=True, authority=SYSTEM)).success
            assert (
                await fs.mkedge(source="/b/secret.md", target="/b/extra.md", edge_type="relates_to", authority=SYSTEM)
            ).success
            assert (await fs.grant("/b", "tenant-b", "read_write", authority=SYSTEM)).success
            assert (await storage.rebuild()).success

            after = await snapshot_tenant_a()
            assert before["ls"] == after["ls"]
            assert before["grep"] == after["grep"]
            assert before["search"] == after["search"]
            assert before["traverse"] == after["traverse"]
            assert before["cli"] == after["cli"]
            assert after["read_secret"] == before["read_secret"]
            assert json.loads(after["read_secret"])["errors"][0]["kind"] == "vfs.not_found"
            assert json.loads(after["read_missing"])["errors"][0]["kind"] == "vfs.not_found"

            # Anonymous access under allow_anonymous=True follows the permission ladder.
            async with (
                _http_client(app) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                pub = await sess.call_tool("read", {"path": "/shared/public.md"})
                assert pub.is_error is False
                hidden = await sess.call_tool("read", {"path": "/b/secret.md"})
                assert hidden.is_error is True and hidden.structured_content is not None
                assert hidden.structured_content["errors"][0]["kind"] == "vfs.unauthenticated"
                write_refused = await sess.call_tool("write", {"path": "/root_write.md", "content": "nope"})
                assert write_refused.is_error is True and write_refused.structured_content is not None
                assert write_refused.structured_content["errors"][0]["kind"] == "vfs.unauthenticated"
            assert not (await fs.stat("/root_write.md", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_two_endpoints_and_tools_filtering(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    tok = sign(lawful_claims(sub="alice"))
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/hello.txt", content="hi", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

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

        async with app.inner.router.lifespan_context(app.inner):
            # /mcp lists ONLY cli (1) and rejects verb calls with -32602.
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                init = await sess.initialize()
                assert init.capabilities.resources is None
                cli_tools = await sess.list_tools()
                assert [t.name for t in cli_tools.tools] == ["cli"]
                with pytest.raises(MCPError) as exc_info:
                    await sess.call_tool("read", {"path": "/hello.txt"})
                assert exc_info.value.code == -32602

                for call in (
                    sess.list_resources(),
                    sess.list_resource_templates(),
                    sess.read_resource("vfs:///hello.txt"),
                ):
                    with pytest.raises(MCPError) as res_exc:
                        await call
                    assert res_exc.value.code == -32601

            # /mcp/verbs lists 21 on DatabaseStorage/InMemoryStorage, rejects cli, DEVELOPER_OPS, and resources.
            async with (
                _http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
                streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                init = await sess.initialize()
                assert init.capabilities.resources is None
                verbs_list = await sess.list_tools()
                names = [t.name for t in verbs_list.tools]
                assert names == sorted(names)
                assert len(names) == 21
                assert "cli" not in names
                assert not (set(names) & set(DEVELOPER_OPS))

                for forbidden in ("cli", "destroy", "set_posture", "nonexistent"):
                    with pytest.raises(MCPError) as exc_info:
                        await sess.call_tool(forbidden, {})
                    assert exc_info.value.code == -32602

                for call in (
                    sess.list_resources(),
                    sess.list_resource_templates(),
                    sess.read_resource("vfs:///hello.txt"),
                ):
                    with pytest.raises(MCPError) as res_exc:
                        await call
                    assert res_exc.value.code == -32601

                # Dynamic capability update: mounting an exec-capable storage raises count to 22.
                await fs.add_mount(_ExecStorage(), "/bin", authority=SYSTEM)
                verbs_22 = await sess.list_tools()
                assert len(verbs_22.tools) == 22
                assert "exec" in [t.name for t in verbs_22.tools]
                await fs.remove_mount("/bin", authority=SYSTEM)

                # Generic dialect floor (search withheld) -> 20 tools.
                with monkeypatch.context() as mp:
                    mp.setattr(storage._host, "_profile", GENERIC)
                    await fs.update_mount("/", refresh_caps=True, authority=SYSTEM)
                    verbs_20 = await sess.list_tools()
                    assert len(verbs_20.tools) == 20
                    assert "search" not in [t.name for t in verbs_20.tools]
                await fs.update_mount("/", refresh_caps=True, authority=SYSTEM)

        # tools="cli" -> /mcp/verbs lists [].
        app_cli_only = _build_http_app(
            fs,
            selection="cli",
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        async with (
            app_cli_only.inner.router.lifespan_context(app_cli_only.inner),
            _http_client(app_cli_only, headers={"Authorization": f"Bearer {tok}"}) as hc,
            streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
            ClientSession(read_s, write_s) as sess,
        ):
            init = await sess.initialize()
            assert init.capabilities.resources is None
            assert (await sess.list_tools()).tools == []

        # tools=frozenset() -> both endpoints list [].
        app_empty = _build_http_app(
            fs,
            selection=frozenset(),
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        async with app_empty.inner.router.lifespan_context(app_empty.inner):
            for path in ("/mcp", "/mcp/verbs"):
                async with (
                    _http_client(app_empty, headers={"Authorization": f"Bearer {tok}"}) as hc,
                    streamable_http_client(f"http://127.0.0.1:8000{path}", http_client=hc) as (read_s, write_s),
                    ClientSession(read_s, write_s) as sess,
                ):
                    init = await sess.initialize()
                    assert init.capabilities.resources is None
                    assert (await sess.list_tools()).tools == []

        # tools=frozenset({"read", "stat"}) -> /mcp/verbs lists ["read", "stat"].
        app_subset = _build_http_app(
            fs,
            selection=frozenset({"read", "stat"}),
            token_verifier=verifier(),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        async with (
            app_subset.inner.router.lifespan_context(app_subset.inner),
            _http_client(app_subset, headers={"Authorization": f"Bearer {tok}"}) as hc,
            streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
            ClientSession(read_s, write_s) as sess,
        ):
            await sess.initialize()
            assert [t.name for t in (await sess.list_tools()).tools] == ["read", "stat"]
    finally:
        await fs.close()


async def test_disconnect_shields_admitted_mutation_and_cancels_read(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _read_fs()
    try:
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.write(path="/slow.txt", content="hi", authority=SYSTEM)).success

        write_entered = asyncio.Event()
        release_write = asyncio.Event()
        write_commits = 0
        orig_write = fs.write

        async def gated_write(*args: Any, **kwargs: Any) -> Any:
            nonlocal write_commits
            write_entered.set()
            await release_write.wait()
            res = await orig_write(*args, **kwargs)
            write_commits += 1
            return res

        read_entered = asyncio.Event()
        read_cancelled = asyncio.Event()

        async def slow_read(*_args: Any, **_kwargs: Any) -> Any:
            read_entered.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                read_cancelled.set()
                raise

        monkeypatch.setattr(fs, "write", gated_write)
        monkeypatch.setattr(fs, "read", slow_read)

        tracker = _MutationTracker()
        auth = RequestAuth(authority=_resolve_stdio_authority(ALICE))
        verbs_server = _build_verbs_server(
            fs, selection="verbs", transport="stdio", stdio_auth=auth, budgets=DEFAULT_BUDGETS, tracker=tracker
        )
        cli_server = _build_cli_server(
            fs, selection="cli", transport="stdio", stdio_auth=auth, budgets=DEFAULT_BUDGETS, tracker=tracker
        )

        # 1. Slow read cancels promptly when client disconnects.
        c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
        s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)
        srv_task = asyncio.create_task(
            verbs_server.run(c2s_recv, s2c_send, verbs_server.create_initialization_options())
        )
        async with ClientSession(cast("Any", s2c_recv), cast("Any", c2s_send)) as sess:
            await sess.initialize()
            read_task = asyncio.create_task(sess.call_tool("read", {"path": "/slow.txt"}))
            await read_entered.wait()
            srv_task.cancel()
            read_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await srv_task
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await read_task
        await asyncio.wait_for(read_cancelled.wait(), timeout=2.0)

        # 2. Admitted mutating verb (write) is shielded and commits once even when caller/server cancels.
        c2s_send2, c2s_recv2 = anyio.create_memory_object_stream[SessionMessage | Exception](16)
        s2c_send2, s2c_recv2 = anyio.create_memory_object_stream[SessionMessage](16)
        srv_task2 = asyncio.create_task(
            verbs_server.run(c2s_recv2, s2c_send2, verbs_server.create_initialization_options())
        )
        async with ClientSession(cast("Any", s2c_recv2), cast("Any", c2s_send2)) as sess:
            await sess.initialize()
            write_call = asyncio.create_task(sess.call_tool("write", {"path": "/shielded.txt", "content": "kept"}))
            await write_entered.wait()
            srv_task2.cancel()
            write_call.cancel()
            release_write.set()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await srv_task2
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await write_call
        await tracker.drain()
        assert write_commits == 1
        assert (await fs.stat("/shielded.txt", authority=SYSTEM)).success

        # 3. Admitted cli call is also shielded on disconnect and commits once.
        write_entered.clear()
        release_write.clear()
        c2s_send3, c2s_recv3 = anyio.create_memory_object_stream[SessionMessage | Exception](16)
        s2c_send3, s2c_recv3 = anyio.create_memory_object_stream[SessionMessage](16)
        srv_task3 = asyncio.create_task(
            cli_server.run(c2s_recv3, s2c_send3, cli_server.create_initialization_options())
        )
        async with ClientSession(cast("Any", s2c_recv3), cast("Any", c2s_send3)) as sess:
            await sess.initialize()
            cli_call = asyncio.create_task(sess.call_tool("cli", {"line": "echo ok > /cli_shielded.txt"}))
            await write_entered.wait()
            srv_task3.cancel()
            cli_call.cancel()
            release_write.set()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await srv_task3
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await cli_call
        await tracker.drain()
        assert write_commits == 2
        assert (await fs.stat("/cli_shielded.txt", authority=SYSTEM)).success
        assert len(fs.mounts()) == 1
    finally:
        await fs.close()


async def test_live_http_and_stdio_serve_and_dns_rebinding(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _read_fs()
    try:
        assert (await fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

        # 1. Verify stdio authority resolution rules.
        assert _resolve_stdio_authority(Authority.anonymous()) == Authority.anonymous()
        custom_svc = Authority.on_behalf_of({ALICE_USER}, actor=SVC_ACTOR)
        assert _resolve_stdio_authority(custom_svc) == custom_svc
        wrapped = _resolve_stdio_authority(ALICE)
        assert wrapped.actor == MCP_DEFAULT_ACTOR and wrapped.subjects == frozenset({ALICE_USER})

        # 2. Live stdio serve() using patched stdio_server memory streams.
        c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
        s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)

        @contextlib.asynccontextmanager
        async def fake_stdio() -> Any:
            yield c2s_recv, s2c_send

        monkeypatch.setattr(sys.modules["vfs.mcp.serve"], "stdio_server", fake_stdio)
        stdio_task = asyncio.create_task(serve(fs, transport="stdio", authority=ALICE, tools="cli"))
        async with ClientSession(cast("Any", s2c_recv), cast("Any", c2s_send)) as sess:
            init = await sess.initialize()
            assert init.capabilities.resources is None
            assert [t.name for t in (await sess.list_tools()).tools] == ["cli"]
            for call in (
                sess.list_resources(),
                sess.list_resource_templates(),
                sess.read_resource("vfs:///a.txt"),
            ):
                with pytest.raises(MCPError) as res_exc:
                    await call
                assert res_exc.value.code == -32601
            out = await sess.call_tool("cli", {"line": "cat /a.txt"})
            assert out.is_error is False and out.structured_content is not None
            assert out.structured_content["stdout"] == "hello"
        await c2s_send.aclose()
        await stdio_task

        # 3. Live HTTP serve() on an ephemeral loopback port + DNS-rebinding Host check.
        port = _free_port()
        tok = sign(lawful_claims(sub="alice"))
        http_task = asyncio.create_task(
            serve(fs, transport="http", token_verifier=verifier(), host="127.0.0.1", port=port)
        )
        try:
            url = f"http://127.0.0.1:{port}"
            async with httpx2.AsyncClient() as hc:
                for _ in range(50):
                    try:
                        r = await hc.post(f"{url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                        if r.status_code == 401:
                            break
                    except httpx2.ConnectError:
                        await asyncio.sleep(0.02)
                else:
                    pytest.fail("HTTP server did not start listening")

                # DNS rebinding check: hostile Host header rejected with 421.
                r_host = await hc.post(
                    f"{url}/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    headers={
                        "Host": "evil.example.com",
                        "Authorization": f"Bearer {tok}",
                        "Accept": "application/json, text/event-stream",
                    },
                )
                assert r_host.status_code == 421

            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok}"}) as hc,
                streamable_http_client(f"{url}/mcp/verbs", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                res = await sess.call_tool("read", {"path": "/a.txt"})
                assert res.is_error is False and res.structured_content is not None
                assert res.structured_content["rows"][0]["content"] == "hello"
        finally:
            http_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await http_task
        assert (await fs.stat("/a.txt", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_serve_edge_helpers_and_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    serve_mod = sys.modules["vfs.mcp.serve"]

    # Non-ASCII and ASCII control characters in Authorization header -> _parse_bearer returns None.
    assert serve_mod._parse_bearer(b"Bearer \xff\xfe") is None
    assert serve_mod._parse_bearer(b"Bearer \x00tok") is None
    assert serve_mod._parse_bearer(b"Bearer tok\x7f") is None

    # _admits_cli("verbs") is False; _security_settings_for is case-insensitive and includes portless loopback.
    assert serve_mod._admits_cli("verbs") is False
    assert serve_mod._security_settings_for("0.0.0.0") is None
    loopback_sec = serve_mod._security_settings_for("LOCALHOST")
    assert loopback_sec is not None and loopback_sec.enable_dns_rebinding_protection is True
    assert "localhost" in loopback_sec.allowed_hosts and "127.0.0.1" in loopback_sec.allowed_hosts
    assert "[::1]" in loopback_sec.allowed_hosts and "http://localhost" in loopback_sec.allowed_origins

    # _request_auth_for ContextVar fallback and missing authority error.
    class _FakeCtx:
        request = None

    with pytest.raises(MCPError) as exc_info:
        serve_mod._request_auth_for(_FakeCtx(), stdio_auth=None)
    assert exc_info.value.code == -32603

    req_auth = RequestAuth(authority=ALICE)
    tok_ctx = serve_mod._REQUEST_AUTH.set(req_auth)
    try:
        assert serve_mod._request_auth_for(_FakeCtx(), stdio_auth=None) is req_auth
    finally:
        serve_mod._REQUEST_AUTH.reset(tok_ctx)

    # _HTTPAuthMiddleware passes non-HTTP ASGI scopes directly to inner app, supports client_id without mapper,
    # ignores client_id on kind="service" tokens, and does not 307-redirect trailing slashes.
    fs = await _read_fs()
    try:
        assert (await fs.write(path="/open.md", content="ok", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read", authority=SYSTEM)).success
        assert (await fs.grant("/", "svc-worker", "read", authority=SYSTEM)).success

        async def handle_cid(tok: str) -> dict[str, object]:
            if tok == "svc-tok":
                return {"sub": "svc-worker", "kind": "service", "client_id": "system"}
            return {"sub": "alice", "client_id": "raw-client-service"}

        mapper_calls: list[str] = []

        def fail_if_called(cid: str) -> str:
            mapper_calls.append(cid)
            raise RuntimeError("must not be invoked for kind=service")

        app = _build_http_app(
            fs,
            selection="cli",
            token_verifier=_CallbackVerifier(handle_cid),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        seen_scopes: list[str] = []

        async def fake_inner(scope: Any, _receive: Any, _send: Any) -> None:
            seen_scopes.append(scope["type"])

        orig_inner = app._app
        app._app = fake_inner
        await cast("Any", app)({"type": "lifespan"}, None, None)
        assert seen_scopes == ["lifespan"]
        app._app = orig_inner

        # Live request on /mcp with client_id (no actor_for_client), list_resource_templates, and trailing-slash 404.
        async with (
            app.inner.router.lifespan_context(app.inner),
            _http_client(app, headers={"Authorization": "Bearer any-tok"}) as hc,
        ):
            slash_cli = await hc.post("http://127.0.0.1:8000/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
            slash_verbs = await hc.post(
                "http://127.0.0.1:8000/mcp/verbs/", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}
            )
            assert slash_cli.status_code == 404 and slash_verbs.status_code == 404

            async with (
                streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                init = await sess.initialize()
                assert init.capabilities.resources is None
                out = await sess.call_tool("cli", {"line": "whoami"})
                assert out.is_error is False and out.structured_content is not None
                assert out.structured_content["stdout"] == "raw-client-service\n"

        # Direct kind="service" token with client_id="system" never calls actor_for_client and succeeds as self-actor.
        svc_app = _build_http_app(
            fs,
            selection="cli",
            token_verifier=_CallbackVerifier(handle_cid),
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=fail_if_called,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        async with (
            svc_app.inner.router.lifespan_context(svc_app.inner),
            _http_client(svc_app, headers={"Authorization": "Bearer svc-tok"}) as hc,
            streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
            ClientSession(read_s, write_s) as sess,
        ):
            await sess.initialize()
            out_svc = await sess.call_tool("cli", {"line": "whoami"})
            assert out_svc.is_error is False and out_svc.structured_content is not None
            assert out_svc.structured_content["stdout"] == "svc-worker\n"
        assert mapper_calls == []

        # _MutationTracker.drain waits for a still-pending background task.
        gate = asyncio.Event()
        tracker = _MutationTracker()

        async def slow_mut() -> None:
            await gate.wait()

        mut_task = asyncio.create_task(tracker.run_shielded(slow_mut()))
        await asyncio.sleep(0)
        drain_task = asyncio.create_task(tracker.drain())
        await asyncio.sleep(0)
        gate.set()
        await drain_task
        await mut_task
    finally:
        await fs.close()

    # _validate_tools returns frozenset for a valid collection.
    assert serve_mod._validate_tools(["read", "stat"], transport="http") == frozenset({"read", "stat"})

    monkeypatch.setitem(sys.modules, "mcp_types", None)
    monkeypatch.delitem(sys.modules, "vfs.mcp.serve", raising=False)
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        importlib.import_module("vfs.mcp.serve")


def _extract_jsonrpc(resp: Any) -> dict[str, Any]:
    """Decode JSON-RPC payload from either ``application/json`` or SSE ``text/event-stream``."""
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                raw = line.removeprefix("data:").strip()
                if raw:
                    return json.loads(raw)
        raise AssertionError(f"no SSE data frame in {resp.text!r}")
    return resp.json()


async def _post_rpc(
    client: Any,
    endpoint: str,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
    req_id: int = 1,
) -> Any:
    hdrs = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": "2025-11-25",
        **(headers or {}),
    }
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    return await client.post(endpoint, json=body, headers=hdrs)


async def _init_http_session(client: Any, endpoint: str, *, headers: dict[str, str] | None = None) -> str:
    resp = await _post_rpc(
        client,
        endpoint,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
        headers=headers,
        req_id=0,
    )
    assert resp.status_code == 200, resp.text
    sid = resp.headers["mcp-session-id"]
    notif_hdrs = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": "2025-11-25",
        "Mcp-Session-Id": sid,
        **(headers or {}),
    }
    notif = await client.post(
        endpoint,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers=notif_hdrs,
    )
    assert notif.status_code in {200, 202}, notif.text
    return sid


async def test_attestation_is_request_local_and_never_a_tool_argument(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Room membership is strictly request-local via ``params._meta['dev.vfs/members']`` on HTTP."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.write(path="/room1.txt", content="r1", authority=SYSTEM)).success
        assert (await fs.write(path="/room2.txt", content="r2", authority=SYSTEM)).success
        assert (await fs.write(path="/bridge.txt", content="br", authority=SYSTEM)).success
        for user in ("a", "b"):
            assert (await fs.grant("/room1.txt", user, "read", authority=SYSTEM)).success
        for user in ("c", "d"):
            assert (await fs.grant("/room2.txt", user, "read", authority=SYSTEM)).success
        assert (await fs.grant("/bridge.txt", "bridge", "read", authority=SYSTEM)).success

        real_verifier = verifier()
        verify_calls: list[str] = []

        async def _spy_verify(tok: str) -> Any:
            verify_calls.append(tok)
            return await real_verifier.verify_token(tok)

        spy_verifier = _CallbackVerifier(_spy_verify)

        bridge_tok = sign(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE, members=["ignored"]))
        unscoped_svc_tok = sign(lawful_claims(sub="other-svc", kind="service"))
        user_tok = sign(lawful_claims(sub="a", scope=ATTEST_MEMBERS_SCOPE))
        bad_id_tok = sign(lawful_claims(sub="system", kind="service", scope=ATTEST_MEMBERS_SCOPE))

        app_strict = _build_http_app(
            fs,
            selection=None,
            token_verifier=spy_verifier,
            host="127.0.0.1",
            allow_anonymous=False,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        app_anon = _build_http_app(
            fs,
            selection=None,
            token_verifier=spy_verifier,
            host="127.0.0.1",
            allow_anonymous=True,
            actor_for_client=None,
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )

        # Spy on fs.read to prove zero storage calls happen on Layer 1/2 refusals.
        read_calls = 0
        orig_read = fs.read

        async def _spy_read(*args: Any, **kwargs: Any) -> Any:
            nonlocal read_calls
            read_calls += 1
            return await orig_read(*args, **kwargs)

        monkeypatch.setattr(fs, "read", _spy_read)
        caplog.set_level(logging.DEBUG, logger="vfs")

        async with (
            app_strict.inner.router.lifespan_context(app_strict.inner),
            _http_client(app_strict) as hc,
        ):
            verbs_sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {bridge_tok}"})
            cli_sid = await _init_http_session(hc, "/mcp", headers={"Authorization": f"Bearer {bridge_tok}"})

            # Row 1: absent bearer with allow_anonymous=False -> HTTP 401 before body parse.
            r401 = await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
                headers={"Mcp-Session-Id": verbs_sid},
            )
            assert r401.status_code == 401 and r401.headers.get("www-authenticate") == "Bearer"

            # Row 2: valid signature with invalid identity -> HTTP 400 before body parse.
            r400 = await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
                headers={"Authorization": f"Bearer {bad_id_tok}", "Mcp-Session-Id": verbs_sid},
            )
            assert r400.status_code == 400 and r400.json()["error"]["kind"] == "vfs.invalid"

            # Row 4: ineligible callers (unscoped service, user with scope) -> JSON-RPC -32602 permission_denied.
            for tok in (unscoped_svc_tok, user_tok):
                r_denied = await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {
                        "name": "read",
                        "arguments": {"path": "/room1.txt"},
                        "_meta": {ATTEST_MEMBERS_META_KEY: ["secret-u"]},
                    },
                    headers={"Authorization": f"Bearer {tok}", "Mcp-Session-Id": verbs_sid},
                )
                body = _extract_jsonrpc(r_denied)
                assert body["error"]["code"] == -32602
                assert body["error"]["data"] == {"kind": "vfs.permission_denied"}
                assert "secret-u" not in json.dumps(body) and tok not in json.dumps(body)

            # Row 5: raw list > MAX_SUBJECTS -> JSON-RPC -32602 vfs.budget_exhausted.authority.
            r_over = await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {
                    "name": "read",
                    "arguments": {"path": "/room1.txt"},
                    "_meta": {ATTEST_MEMBERS_META_KEY: ["a"] * (MAX_SUBJECTS + 1)},
                },
                headers={"Authorization": f"Bearer {bridge_tok}", "Mcp-Session-Id": verbs_sid},
            )
            body_over = _extract_jsonrpc(r_over)
            assert body_over["error"]["code"] == -32602
            assert body_over["error"]["data"] == {"kind": "vfs.budget_exhausted.authority"}

            # Row 6: explicit null, empty list, self-id, invalid entry -> JSON-RPC -32602 vfs.invalid.
            for bad_members in (None, [], ["bridge"], ["secret-bad\x00"]):
                r_bad = await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {
                        "name": "read",
                        "arguments": {"path": "/room1.txt"},
                        "_meta": {ATTEST_MEMBERS_META_KEY: bad_members},
                    },
                    headers={"Authorization": f"Bearer {bridge_tok}", "Mcp-Session-Id": verbs_sid},
                )
                body_bad = _extract_jsonrpc(r_bad)
                assert body_bad["error"]["code"] == -32602
                assert body_bad["error"]["data"] == {"kind": "vfs.invalid"}
                assert "secret-bad" not in json.dumps(body_bad)

            assert read_calls == 0  # zero storage calls on every refusal

            # Interleave room 1, room 2, and ordinary call (no _meta) on reused sessions across /mcp and /mcp/verbs.
            verbs_hdr = {"Authorization": f"Bearer {bridge_tok}", "Mcp-Session-Id": verbs_sid}
            cli_hdr = {"Authorization": f"Bearer {bridge_tok}", "Mcp-Session-Id": cli_sid}
            verify_calls.clear()

            # Check schemas carry zero identity/member fields and tools/list + resources/list + templates accept _meta.
            r_tools = await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/list",
                {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
                headers=verbs_hdr,
            )
            tools_list = _extract_jsonrpc(r_tools)["result"]["tools"]
            for tool in tools_list:
                props = tool["inputSchema"].get("properties", {})
                assert "members" not in props and "dev.vfs/members" not in props and "authority" not in props

            r_res_list = await _post_rpc(
                hc,
                "/mcp/verbs",
                "resources/list",
                {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
                headers=verbs_hdr,
            )
            assert _extract_jsonrpc(r_res_list)["error"]["code"] == -32601

            r_res_tpl = await _post_rpc(
                hc,
                "/mcp/verbs",
                "resources/templates/list",
                {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
                headers=verbs_hdr,
            )
            assert _extract_jsonrpc(r_res_tpl)["error"]["code"] == -32601

            # Room 1 reads /room1.txt, Room 2 reads /room2.txt, ordinary call reads /bridge.txt (and NOT /room1.txt).
            r1 = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {
                        "name": "read",
                        "arguments": {"path": "/room1.txt"},
                        "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]},
                    },
                    headers=verbs_hdr,
                )
            )
            assert r1["result"]["isError"] is False and r1["result"]["structuredContent"]["rows"][0]["content"] == "r1"

            r2 = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {
                        "name": "read",
                        "arguments": {"path": "/room2.txt"},
                        "_meta": {ATTEST_MEMBERS_META_KEY: ["c", "d"]},
                    },
                    headers=verbs_hdr,
                )
            )
            assert r2["result"]["isError"] is False and r2["result"]["structuredContent"]["rows"][0]["content"] == "r2"

            # Next call WITHOUT _meta reverts immediately to bridge's own authority (JWT members ignored).
            r_ord = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/bridge.txt"}},
                    headers=verbs_hdr,
                )
            )
            assert (
                r_ord["result"]["isError"] is False
                and r_ord["result"]["structuredContent"]["rows"][0]["content"] == "br"
            )

            r_no_inherit = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/room1.txt"}},
                    headers=verbs_hdr,
                )
            )
            assert r_no_inherit["result"]["isError"] is True

            # /mcp cli endpoint also honors _meta per request.
            r_cli = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp",
                    "tools/call",
                    {
                        "name": "cli",
                        "arguments": {"line": "cat /room1.txt"},
                        "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]},
                    },
                    headers=cli_hdr,
                )
            )
            assert r_cli["result"]["isError"] is False and r_cli["result"]["structuredContent"]["stdout"] == "r1"

            # Passing members as a misplaced tool argument is refused as vfs.invalid, not accepted as attestation.
            r_misplaced = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/room1.txt", "members": ["a", "b"]}},
                    headers=verbs_hdr,
                )
            )
            assert r_misplaced["result"]["isError"] is True
            assert r_misplaced["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.invalid"

            # Exactly 1 verify_token call per HTTP request above (9 requests).
            assert len(verify_calls) == 9

        # Row 3: allow_anonymous=True + absent bearer + dev.vfs/members -> JSON-RPC -32602 vfs.unauthenticated.
        async with (
            app_anon.inner.router.lifespan_context(app_anon.inner),
            _http_client(app_anon) as hc_anon,
        ):
            anon_sid = await _init_http_session(hc_anon, "/mcp/verbs")
            r_anon = _extract_jsonrpc(
                await _post_rpc(
                    hc_anon,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a"]}},
                    headers={"Mcp-Session-Id": anon_sid},
                )
            )
            assert r_anon["error"]["code"] == -32602
            assert r_anon["error"]["data"] == {"kind": "vfs.unauthenticated"}

        # Row 7: stdio supplying dev.vfs/members -> JSON-RPC -32602 vfs.invalid.
        stdio_srv = _build_cli_server(
            fs,
            selection="cli",
            transport="stdio",
            stdio_auth=RequestAuth(authority=Authority.of(Principal("bridge", kind="service")), verified_claims=None),
            budgets=DEFAULT_BUDGETS,
            tracker=_MutationTracker(),
        )
        c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](4)
        s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](4)
        srv_task = asyncio.create_task(stdio_srv.run(c2s_recv, s2c_send, stdio_srv.create_initialization_options()))
        try:
            init_req = mcp_types.JSONRPCRequest(
                jsonrpc="2.0",
                id=1,
                method="initialize",
                params={
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "t", "version": "0"},
                },
            )
            await c2s_send.send(SessionMessage(init_req))
            await s2c_recv.receive()
            await c2s_send.send(
                SessionMessage(mcp_types.JSONRPCNotification(jsonrpc="2.0", method="notifications/initialized"))
            )
            call_req = mcp_types.JSONRPCRequest(
                jsonrpc="2.0",
                id=2,
                method="tools/call",
                params={"name": "cli", "arguments": {"line": "ls"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a"]}},
            )
            await c2s_send.send(SessionMessage(call_req))
            reply_msg = await s2c_recv.receive()
            assert isinstance(reply_msg.message, mcp_types.JSONRPCError)
            assert reply_msg.message.error.code == -32602
            assert reply_msg.message.error.data == {"kind": "vfs.invalid"}
        finally:
            await c2s_send.aclose()
            await s2c_send.aclose()
            await srv_task
            await c2s_recv.aclose()
            await s2c_recv.aclose()

        # Zero bearer token leaks in logs.
        all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
        assert bridge_tok not in all_logs
    finally:
        await fs.close()


async def test_room_sees_only_what_every_member_can_read() -> None:
    """Attested room access equals the meet of all members' rights and never leaks hidden files."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/public", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/shared.txt", content="shared-body", authority=SYSTEM)).success
        assert (
            await fs.write(path="/public/readme.txt", content="public-body", parents=True, authority=SYSTEM)
        ).success
        assert (await fs.grant("/shared.txt", "a", "read", authority=SYSTEM)).success
        assert (await fs.grant("/shared.txt", "b", "read", authority=SYSTEM)).success

        tok = sign(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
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

        async with (
            app.inner.router.lifespan_context(app.inner),
            _http_client(app) as hc,
        ):
            base_hdrs = {"Authorization": f"Bearer {tok}"}
            verbs_sid = await _init_http_session(hc, "/mcp/verbs", headers=base_hdrs)
            cli_sid = await _init_http_session(hc, "/mcp", headers=base_hdrs)
            hdrs = {**base_hdrs, "Mcp-Session-Id": verbs_sid}
            cli_hdrs = {**base_hdrs, "Mcp-Session-Id": cli_sid}
            room_ab = {ATTEST_MEMBERS_META_KEY: ["a", "b"]}

            # Snapshot listing and missing-file read errors BEFORE private files exist.
            ls_before = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "ls", "arguments": {"path": "/"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            missing_a = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/only_a.txt"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            missing_b = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/only_bridge.txt"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            assert missing_a["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.not_found"
            assert missing_b["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.not_found"

            # Now create private files granted to 'a' alone and 'bridge' alone.
            assert (await fs.write(path="/only_a.txt", content="a-secret", authority=SYSTEM)).success
            assert (await fs.write(path="/only_bridge.txt", content="bridge-secret", authority=SYSTEM)).success
            assert (await fs.grant("/only_a.txt", "a", "read", authority=SYSTEM)).success
            assert (await fs.grant("/only_bridge.txt", "bridge", "read", authority=SYSTEM)).success

            # Listings and denied-read error payloads remain identical (zero leakage).
            ls_after = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "ls", "arguments": {"path": "/"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            assert [r["path"] for r in ls_after["result"]["structuredContent"]["rows"]] == [
                r["path"] for r in ls_before["result"]["structuredContent"]["rows"]
            ]
            assert {r["path"] for r in ls_after["result"]["structuredContent"]["rows"]} == {"/public", "/shared.txt"}

            denied_a = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/only_a.txt"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            denied_b = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/only_bridge.txt"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            assert denied_a["result"]["structuredContent"] == missing_a["result"]["structuredContent"]
            assert denied_b["result"]["structuredContent"] == missing_b["result"]["structuredContent"]

            # read and cli succeed on /shared.txt and hide /only_a.txt & /only_bridge.txt.
            r_shared = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/shared.txt"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            assert r_shared["result"]["structuredContent"]["rows"][0]["content"] == "shared-body"

            cli_shared = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp",
                    "tools/call",
                    {"name": "cli", "arguments": {"line": "cat /shared.txt"}, "_meta": room_ab},
                    headers=cli_hdrs,
                )
            )
            assert cli_shared["result"]["structuredContent"]["stdout"] == "shared-body"

            # Adding an unseen third member immediately hides /shared.txt while keeping /public/readme.txt readable.
            room_abc = {ATTEST_MEMBERS_META_KEY: ["a", "b", "unseen-c"]}
            r_hidden = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/shared.txt"}, "_meta": room_abc},
                    headers=hdrs,
                )
            )
            assert r_hidden["result"]["isError"] is True
            assert r_hidden["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.not_found"

            r_pub = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/public/readme.txt"}, "_meta": room_abc},
                    headers=hdrs,
                )
            )
            assert r_pub["result"]["isError"] is False
            assert r_pub["result"]["structuredContent"]["rows"][0]["content"] == "public-body"

            # Revoking b's grant immediately hides /shared.txt for ["a", "b"].
            assert (await fs.revoke("/shared.txt", "b", authority=SYSTEM)).success
            r_revoked = _extract_jsonrpc(
                await _post_rpc(
                    hc,
                    "/mcp/verbs",
                    "tools/call",
                    {"name": "read", "arguments": {"path": "/shared.txt"}, "_meta": room_ab},
                    headers=hdrs,
                )
            )
            assert r_revoked["result"]["isError"] is True
            assert r_revoked["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.not_found"
    finally:
        await fs.close()
