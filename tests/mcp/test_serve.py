"""Tests for ``vfs.mcp.serve``: startup validation, posture inventory, HTTP auth, endpoints, tenants, shielding."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import inspect
import json
import logging
import sys
from contextlib import asynccontextmanager
from dataclasses import MISSING, dataclass, fields
from typing import TYPE_CHECKING, Any, cast

import anyio
import httpx2
import mcp.types as types
import mcp_types
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import MCPError
from mcp.shared.message import SessionMessage
from sqlalchemy import select

from mcp import Client
from tests.mcp.conftest import SYSTEM, CallbackVerifier, free_port, mcp_http_client
from tests.support.base_doubles import NO_TOOLS
from tests.support.mcp_http import RecordingServer
from tests.support.tokens import lawful_claims, sign, verifier
from vfs import AsyncVirtualFileSystem, Credential, Decision, InMemoryStorage, policy
from vfs import tool as register_tool
from vfs.authority import ATTEST_MEMBERS_SCOPE, MAX_SUBJECTS, Authority, Principal
from vfs.credentials import inbound_credential
from vfs.mcp import HttpTransport, StdioTransport, http_app, serve
from vfs.mcp.budgets import DEFAULT_BUDGETS, WireBudgets
from vfs.mcp.serve import (
    ATTEST_MEMBERS_META_KEY,
    MCP_DEFAULT_ACTOR,
    RequestAuth,
    _build_server,
    _MutationTracker,
    _resolve_stdio_authority,
)
from vfs.mcp.testing import from_call_tool_result
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as mcp_transport_module
from vfs.models import EntryRow
from vfs.ops import DEVELOPER_OPS
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, Run, Rungs, classified, refused
from vfs.steps import ExecStep
from vfs.storage.backends.database.dialects import GENERIC

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Callable

serve_mod: Any = sys.modules["vfs.mcp.serve"]

ALICE_USER = Principal("alice", kind="user")
ALICE = Authority.of(ALICE_USER)
BOB = Authority.of(Principal("bob", kind="user"))
SVC_ACTOR = Principal("service:custom-cli", kind="service")
BASE_RPC_HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28"}
TOOLS_LIST_BODY = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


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


@contextlib.asynccontextmanager
async def _mcp_session(
    app: Any,
    endpoint: str,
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


async def _call_resource_method(sess: ClientSession, method: str, uri: str = "vfs:///hello.txt") -> Any:
    if method == "list_resources":
        return await sess.list_resources()
    if method == "list_resource_templates":
        return await sess.list_resource_templates()
    return await sess.read_resource(uri)


async def _wait_for_http_ready(client: httpx2.AsyncClient, url: str) -> None:
    for _ in range(50):
        try:
            resp = await client.post(f"{url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            if resp.status_code == 401:
                return
        except httpx2.ConnectError:
            await asyncio.sleep(0.02)
    pytest.fail("HTTP server did not start listening")


# ---------------------------------------------------------------------------
# Startup validation
# ---------------------------------------------------------------------------


@pytest.fixture
async def spied_read_fs(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[AsyncVirtualFileSystem, list[str]]]:
    """Read-posture VFS whose ``open_postures`` calls are recorded."""
    storage_calls: list[str] = []
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
    orig_open = storage.open_postures

    async def spy_open() -> Any:
        storage_calls.append("open_postures")
        return await orig_open()

    monkeypatch.setattr(storage, "open_postures", spy_open)
    try:
        yield fs, storage_calls
    finally:
        await fs.close()


async def test_serve_rejects_non_vfs_argument() -> None:
    serve_any: Any = serve
    with pytest.raises(TypeError, match="AsyncVirtualFileSystem"):
        await serve_any("not-a-fs", transport="stdio", authority=ALICE)


@pytest.mark.parametrize("transport", ["stdio", "http"])
@pytest.mark.parametrize("allow_open", [False, True], ids=["closed", "allow-open"])
async def test_serve_rejects_system_default_authority(transport: str, allow_open: bool) -> None:
    sys_fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM)
    try:
        kwargs: dict[str, Any] = {"transport": transport, "allow_open": allow_open}
        if transport == "stdio":
            kwargs["authority"] = ALICE
        else:
            kwargs["token_verifier"] = verifier()
        with pytest.raises(ValueError, match="default_authority"):
            await serve(sys_fs, **kwargs)
    finally:
        await sys_fs.close()


async def test_serve_allows_non_system_default_authority_past_fs_check() -> None:
    non_sys_fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=ALICE)
    serve_any: Any = serve
    try:
        with pytest.raises(ValueError, match="transport"):
            await serve_any(non_sys_fs, transport="ws", authority=ALICE)
    finally:
        await non_sys_fs.close()


BAD_STDIO_OPTIONS: dict[str, tuple[dict[str, Any], type[Exception], str]] = {
    "non-bool-allow-open": ({"authority": ALICE, "allow_open": 1}, TypeError, "allow_open"),
    "bad-budgets": ({"authority": ALICE, "budgets": {}}, TypeError, "budgets"),
    "missing-authority": ({}, TypeError, "Authority"),
    "system-authority": ({"authority": SYSTEM}, ValueError, "system"),
    "token-verifier-set": ({"authority": ALICE, "token_verifier": verifier}, ValueError, "token_verifier"),
    "allow-anonymous-true": ({"authority": ALICE, "allow_anonymous": True}, ValueError, "allow_anonymous"),
    "actor-for-client-set": ({"authority": ALICE, "actor_for_client": lambda c: c}, ValueError, "actor_for_client"),
    "non-service-actor": (
        {"authority": Authority.on_behalf_of({ALICE_USER}, actor=Principal("bob", kind="user"))},
        ValueError,
        "service actor",
    ),
    "cli-combined-with-verb": ({"authority": ALICE, "tools": {"cli", "read"}}, ValueError, "tools"),
}


@pytest.mark.parametrize(("raw_kwargs", "error", "match"), BAD_STDIO_OPTIONS.values(), ids=BAD_STDIO_OPTIONS.keys())
async def test_serve_rejects_invalid_stdio_options(
    spied_read_fs: tuple[AsyncVirtualFileSystem, list[str]],
    raw_kwargs: dict[str, Any],
    error: type[Exception],
    match: str,
) -> None:
    fs, storage_calls = spied_read_fs
    serve_any: Any = serve
    kwargs = {k: (v() if k == "token_verifier" and callable(v) else v) for k, v in raw_kwargs.items()}
    with pytest.raises(error, match=match):
        await serve_any(fs, transport="stdio", **kwargs)
    assert storage_calls == []


BAD_HTTP_OPTIONS: dict[str, tuple[dict[str, Any], type[Exception], str]] = {
    "non-bool-allow-anonymous": ({"allow_anonymous": "yes"}, TypeError, "allow_anonymous"),
    "missing-verifier": ({"token_verifier": None}, TypeError, "TokenVerifier"),
    "authority-set": ({"authority": ALICE}, ValueError, "authority"),
    "blank-host": ({"host": "   "}, ValueError, "host"),
    "non-str-host": ({"host": 8000}, TypeError, "host"),
    "negative-port": ({"port": -1}, ValueError, "port"),
    "port-too-high": ({"port": 65536}, ValueError, "port"),
    "bool-port": ({"port": True}, TypeError, "port"),
    "str-port": ({"port": "8000"}, TypeError, "port"),
    "non-callable-actor-mapper": ({"actor_for_client": 123}, TypeError, "actor_for_client"),
    "tools-bare-verb-str": ({"tools": "read"}, ValueError, "tools"),
    "tools-empty-str": ({"tools": ""}, ValueError, "tools"),
    "tools-bytes": ({"tools": b"cli"}, TypeError, "tools"),
    "tools-int-item": ({"tools": [123]}, TypeError, "tools"),
    "tools-non-collection": ({"tools": 42}, TypeError, "tools"),
}


@pytest.mark.parametrize(("overrides", "error", "match"), BAD_HTTP_OPTIONS.values(), ids=BAD_HTTP_OPTIONS.keys())
async def test_serve_rejects_invalid_http_options(
    spied_read_fs: tuple[AsyncVirtualFileSystem, list[str]],
    overrides: dict[str, Any],
    error: type[Exception],
    match: str,
) -> None:
    fs, storage_calls = spied_read_fs
    serve_any: Any = serve
    kwargs: dict[str, Any] = {"token_verifier": verifier(), **overrides}
    with pytest.raises(error, match=match):
        await serve_any(fs, transport="http", **kwargs)
    assert storage_calls == []


async def test_serve_rejects_a_transport_that_is_neither_a_name_nor_a_value(read_fs: AsyncVirtualFileSystem) -> None:
    serve_any: Any = serve
    with pytest.raises(TypeError, match="transport must be"):
        await serve_any(read_fs, transport=42, authority=ALICE)
    with pytest.raises(ValueError, match="transport must be"):
        await serve_any(read_fs, transport="ws", authority=ALICE)


async def test_serve_rejects_closed_router() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.close()
    with pytest.raises(ValueError, match="closed"):
        await serve(fs, transport="stdio", authority=ALICE)


async def test_serve_accepts_transport_config_object(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[HttpTransport] = []

    async def noop_http(_fs: AsyncVirtualFileSystem, cfg: HttpTransport) -> None:
        seen.append(cfg)

    monkeypatch.setattr(serve_mod, "_serve_http", noop_http)
    cfg = HttpTransport(token_verifier=verifier())
    await serve(read_fs, transport=cfg)
    assert seen == [cfg]


@pytest.fixture
def served_configs(monkeypatch: pytest.MonkeyPatch) -> list[StdioTransport | HttpTransport]:
    """The transport values ``serve`` hands its two serving loops, which are replaced by recorders."""
    seen: list[StdioTransport | HttpTransport] = []

    async def record(_fs: AsyncVirtualFileSystem, config: StdioTransport | HttpTransport) -> None:
        seen.append(config)

    monkeypatch.setattr(serve_mod, "_serve_http", record)
    monkeypatch.setattr(serve_mod, "_serve_stdio", record)
    return seen


def _map_client(client_id: str) -> str:
    return f"service:{client_id}"


_SMALL_BUDGETS = WireBudgets(text=7)

KEYWORDS_AN_HTTP_VALUE_LEAVES: dict[str, Any] = {
    "host": "127.0.0.2",
    "port": 8123,
    "tools": {"read"},
    "allow_open": True,
    "allow_anonymous": True,
    "actor_for_client": _map_client,
    "budgets": _SMALL_BUDGETS,
}

KEYWORDS_A_STDIO_VALUE_LEAVES: dict[str, Any] = {
    "tools": {"read"},
    "allow_open": True,
    "budgets": _SMALL_BUDGETS,
}


@pytest.mark.parametrize("keyword", list(KEYWORDS_AN_HTTP_VALUE_LEAVES))
async def test_serve_honours_a_keyword_an_http_transport_value_leaves_unset(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any], keyword: str
) -> None:
    serve_any: Any = serve
    setting = KEYWORDS_AN_HTTP_VALUE_LEAVES[keyword]
    token_verifier = verifier()
    await serve_any(read_fs, transport=HttpTransport(token_verifier=token_verifier), **{keyword: setting})
    assert served_configs == [HttpTransport(token_verifier=token_verifier, **{keyword: setting})]


@pytest.mark.parametrize("keyword", list(KEYWORDS_A_STDIO_VALUE_LEAVES))
async def test_serve_honours_a_keyword_a_stdio_transport_value_leaves_unset(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any], keyword: str
) -> None:
    serve_any: Any = serve
    setting = KEYWORDS_A_STDIO_VALUE_LEAVES[keyword]
    await serve_any(read_fs, transport=StdioTransport(authority=ALICE), **{keyword: setting})
    assert served_configs == [StdioTransport(authority=ALICE, **{keyword: setting})]


@pytest.mark.parametrize("keyword", list(KEYWORDS_AN_HTTP_VALUE_LEAVES))
async def test_serve_refuses_a_keyword_an_http_transport_value_already_states(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any], keyword: str
) -> None:
    serve_any: Any = serve
    stated = HttpTransport(token_verifier=verifier(), **{keyword: KEYWORDS_AN_HTTP_VALUE_LEAVES[keyword]})
    other = {**KEYWORDS_AN_HTTP_VALUE_LEAVES, "host": "127.0.0.3", "port": 8124, "tools": {"stat"}}[keyword]
    with pytest.raises(ValueError, match=rf"\b{keyword}\b"):
        await serve_any(read_fs, transport=stated, **{keyword: other})
    assert served_configs == []


@pytest.mark.parametrize(
    ("value", "keyword", "setting"),
    [
        (lambda: HttpTransport(token_verifier=verifier()), "token_verifier", verifier),
        (lambda: HttpTransport(token_verifier=verifier()), "authority", lambda: ALICE),
        (lambda: StdioTransport(authority=ALICE), "authority", lambda: BOB),
        (lambda: StdioTransport(authority=ALICE), "token_verifier", verifier),
        (lambda: StdioTransport(authority=ALICE), "host", lambda: "127.0.0.2"),
        (lambda: StdioTransport(authority=ALICE), "port", lambda: 8123),
        (lambda: StdioTransport(authority=ALICE), "allow_anonymous", lambda: True),
        (lambda: StdioTransport(authority=ALICE), "actor_for_client", lambda: _map_client),
    ],
    ids=[
        "http-value-states-its-verifier",
        "http-takes-no-authority",
        "stdio-value-states-its-authority",
        "stdio-takes-no-verifier",
        "stdio-takes-no-host",
        "stdio-takes-no-port",
        "stdio-takes-no-allow-anonymous",
        "stdio-takes-no-actor-mapper",
    ],
)
async def test_serve_refuses_a_keyword_a_transport_value_cannot_take(
    read_fs: AsyncVirtualFileSystem,
    served_configs: list[Any],
    value: Callable[[], Any],
    keyword: str,
    setting: Callable[[], Any],
) -> None:
    serve_any: Any = serve
    with pytest.raises(ValueError, match=rf"\b{keyword}\b"):
        await serve_any(read_fs, transport=value(), **{keyword: setting()})
    assert served_configs == []


async def test_serve_validates_a_keyword_it_adds_to_a_transport_value(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any]
) -> None:
    serve_any: Any = serve
    with pytest.raises(TypeError, match="allow_anonymous must be a bool"):
        await serve_any(read_fs, transport=HttpTransport(token_verifier=verifier()), allow_anonymous=0)
    with pytest.raises(ValueError, match="combine 'cli'"):
        await serve_any(read_fs, transport=StdioTransport(authority=ALICE), tools={"cli", "read"})
    assert served_configs == []


def test_every_keyword_of_serve_is_a_field_of_a_transport_value_and_defaults_to_one_unstated_mark() -> None:
    signature = inspect.signature(serve)
    keywords = set(signature.parameters) - {"fs", "transport"}
    assert keywords == {item.name for kind in (StdioTransport, HttpTransport) for item in fields(kind)}
    marks = {id(signature.parameters[name].default) for name in keywords}
    assert len(marks) == 1
    # The mark reads as what it means wherever a signature is printed.
    assert f"port: 'int' = {signature.parameters['port'].default!r}" in str(signature)
    assert repr(signature.parameters["port"].default) == "<unstated>"


A_SETTING_OF_EACH_KEYWORD: dict[str, Callable[[], Any]] = {
    "authority": lambda: ALICE,
    "token_verifier": verifier,
    "host": lambda: "127.0.0.2",
    "port": lambda: 8123,
    "tools": lambda: {"read"},
    "allow_open": lambda: True,
    "allow_anonymous": lambda: True,
    "actor_for_client": lambda: _map_client,
    "budgets": lambda: _SMALL_BUDGETS,
}
_SERVE_KEYWORDS = [name for name in inspect.signature(serve).parameters if name not in ("fs", "transport")]
_NAMED_TRANSPORTS: dict[str, tuple[type[StdioTransport] | type[HttpTransport], str]] = {
    "stdio": (StdioTransport, "authority"),
    "http": (HttpTransport, "token_verifier"),
}


@pytest.mark.parametrize("name", list(_NAMED_TRANSPORTS))
@pytest.mark.parametrize("keyword", _SERVE_KEYWORDS)
async def test_serve_with_a_named_transport_honours_or_refuses_every_keyword(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any], keyword: str, name: str
) -> None:
    serve_any: Any = serve
    kind, required = _NAMED_TRANSPORTS[name]
    stated = {required: A_SETTING_OF_EACH_KEYWORD[required](), keyword: A_SETTING_OF_EACH_KEYWORD[keyword]()}
    if keyword in {item.name for item in fields(kind)}:
        await serve_any(read_fs, transport=name, **stated)
        assert served_configs == [kind(**stated)]
    else:
        with pytest.raises(ValueError, match=rf"^{keyword} cannot be set for {name} transport$"):
            await serve_any(read_fs, transport=name, **stated)
        assert served_configs == []


_KEYWORDS_A_TRANSPORT_LACKS = [
    (name, keyword)
    for name, (kind, _) in _NAMED_TRANSPORTS.items()
    for keyword in _SERVE_KEYWORDS
    if keyword not in {item.name for item in fields(kind)}
]


@pytest.mark.parametrize(("name", "keyword"), _KEYWORDS_A_TRANSPORT_LACKS)
async def test_serve_refuses_a_keyword_in_the_same_words_beside_a_name_and_beside_a_value(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any], name: str, keyword: str
) -> None:
    serve_any: Any = serve
    kind, required = _NAMED_TRANSPORTS[name]
    first, setting = A_SETTING_OF_EACH_KEYWORD[required](), A_SETTING_OF_EACH_KEYWORD[keyword]()
    with pytest.raises(ValueError) as beside_a_name:
        await serve_any(read_fs, transport=name, **{required: first, keyword: setting})
    with pytest.raises(ValueError) as beside_a_value:
        await serve_any(read_fs, transport=kind(**{required: first}), **{keyword: setting})
    assert str(beside_a_name.value) == str(beside_a_value.value)


def _default_of(keyword: str) -> object:
    """What a transport value holds for *keyword* when it is not set: the field's default, ``None`` if required."""
    [default, *_] = [
        None if item.default is MISSING else item.default
        for kind in (StdioTransport, HttpTransport)
        for item in fields(kind)
        if item.name == keyword
    ]
    return default


@pytest.mark.parametrize("name", list(_NAMED_TRANSPORTS))
@pytest.mark.parametrize("keyword", _SERVE_KEYWORDS)
async def test_serve_reads_a_keyword_passed_at_its_default_as_stated_beside_a_name_and_beside_a_value(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any], keyword: str, name: str
) -> None:
    serve_any: Any = serve
    kind, required = _NAMED_TRANSPORTS[name]
    first, default = A_SETTING_OF_EACH_KEYWORD[required](), _default_of(keyword)
    already = rf"^{keyword} is already set by the {kind.__name__} value"
    if keyword not in {item.name for item in fields(kind)}:
        lacks = rf"^{keyword} cannot be set for {name} transport$"
        with pytest.raises(ValueError, match=lacks):
            await serve_any(read_fs, transport=name, **{required: first, keyword: default})
        with pytest.raises(ValueError, match=lacks):
            await serve_any(read_fs, transport=kind(**{required: first}), **{keyword: default})
        assert served_configs == []
    elif keyword == required:
        # Beside a name the value's own check refuses a required setting stated as nothing, a wrong type.
        with pytest.raises(TypeError, match="requires"):
            await serve_any(read_fs, transport=name, **{keyword: default})
        for passed in (first, default):
            with pytest.raises(ValueError, match=already):
                await serve_any(read_fs, transport=kind(**{required: first}), **{keyword: passed})
        assert served_configs == []
    else:
        # A field the value leaves at its default takes the keyword, and the default changes nothing.
        await serve_any(read_fs, transport=name, **{required: first, keyword: default})
        await serve_any(read_fs, transport=kind(**{required: first}), **{keyword: default})
        assert served_configs == [kind(**{required: first})] * 2
        # A value that carries the field refuses the keyword, even one equal to what it carries.
        setting = A_SETTING_OF_EACH_KEYWORD[keyword]()
        for passed in (setting, default):
            with pytest.raises(ValueError, match=already):
                await serve_any(read_fs, transport=kind(**{required: first, keyword: setting}), **{keyword: passed})
        assert len(served_configs) == 2


async def test_serve_with_a_named_transport_names_the_keyword_before_the_setting_it_lacks(
    read_fs: AsyncVirtualFileSystem, served_configs: list[Any]
) -> None:
    serve_any: Any = serve
    with pytest.raises(ValueError, match=r"^host cannot be set for stdio transport$"):
        await serve_any(read_fs, transport="stdio", host="0.0.0.0")
    assert served_configs == []


async def test_live_http_serve_with_a_transport_value_serves_only_the_tools_keyword(
    read_fs: AsyncVirtualFileSystem,
) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    port = free_port()
    value = HttpTransport(token_verifier=verifier(), port=port)
    http_task = asyncio.create_task(serve(read_fs, transport=value, tools={"read"}))
    listed: dict[str, list[str]] = {}
    try:
        url = f"http://127.0.0.1:{port}"
        async with httpx2.AsyncClient() as hc:
            await _wait_for_http_ready(hc, url)
        for endpoint in ("/mcp", "/mcp/verbs"):
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {sign(lawful_claims(sub='alice'))}"}) as hc,
                streamable_http_client(f"{url}{endpoint}", http_client=hc) as (read_s, write_s),
                ClientSession(read_s, write_s) as sess,
            ):
                await sess.initialize()
                listed[endpoint] = [tool.name for tool in (await sess.list_tools()).tools]
    finally:
        http_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await http_task
    assert listed == {"/mcp": [], "/mcp/verbs": ["read"]}


# ---------------------------------------------------------------------------
# Posture inventory
# ---------------------------------------------------------------------------


@pytest.fixture
async def mixed_posture_fs(read_fs: AsyncVirtualFileSystem) -> AsyncVirtualFileSystem:
    """Multi-mount VFS combining open, closed, grant-only, grantless, and unverified mounts."""
    assert (await read_fs.set_posture("/nested", "add", authority=SYSTEM)).success
    assert (await read_fs.set_posture("/contrib", "contribute", authority=SYSTEM)).success
    assert (await read_fs.set_posture("/rw", "read_write", authority=SYSTEM)).success
    assert (await read_fs.grant("/named", "alice", "read_write", authority=SYSTEM)).success
    assert (await read_fs.grant("/grouped", "group:eng", "read_write", authority=SYSTEM)).success

    await read_fs.add_mount(InMemoryStorage(), "/closed", posture="none", authority=SYSTEM)
    await read_fs.add_mount(InMemoryStorage(), "/sub", posture="read", authority=SYSTEM)
    assert (await read_fs.set_posture("/sub/drop", "add", authority=SYSTEM)).success
    await read_fs.add_mount(_StubStorage(), "/grantless", authority=SYSTEM)
    await read_fs.add_mount(_UnverifiedGrantsStorage(), "/unverified", authority=SYSTEM)
    return read_fs


async def test_serve_refuses_open_bindings_listing_every_rebased_prefix(
    mixed_posture_fs: AsyncVirtualFileSystem,
) -> None:
    with pytest.raises(ValueError) as exc_info:
        await serve(mixed_posture_fs, transport="http", token_verifier=verifier(), allow_open=False)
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


async def test_serve_logs_one_warning_per_open_binding_when_allow_open(
    mixed_posture_fs: AsyncVirtualFileSystem,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def noop_http(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(serve_mod, "_serve_http", noop_http)
    with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
        await serve(mixed_posture_fs, transport="http", token_verifier=verifier(), allow_open=True)
    warnings = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.WARNING]
    assert len(warnings) == 4
    assert not any("/closed" in w for w in warnings)


async def test_the_check_names_no_shipped_word(
    read_fs: AsyncVirtualFileSystem,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The words vfs ships are never named by the check, which names a host's tools alone."""

    async def noop_http(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(serve_mod, "_serve_http", noop_http)
    assert "/bin/grep" in (await read_fs.ls("/bin", authority=Authority.anonymous())).paths
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        await serve(read_fs, transport="http", token_verifier=verifier(), allow_open=False)
    assert [rec.getMessage() for rec in caplog.records if rec.levelno >= logging.WARNING] == []
    assert (await read_fs.set_posture("/", "contribute", authority=SYSTEM)).success
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
        await serve(read_fs, transport="http", token_verifier=verifier(), allow_open=True)
    warnings = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "/bin" not in warnings[0]


async def test_serve_raises_runtime_error_when_posture_inspector_fails(read_fs: AsyncVirtualFileSystem) -> None:
    await read_fs.add_mount(_BrokenOpenPosturesStorage(), "/broken", authority=SYSTEM)
    with pytest.raises(RuntimeError, match="/broken"):
        await serve(read_fs, transport="http", token_verifier=verifier(), allow_open=True)


async def test_serve_raises_runtime_error_when_mount_topology_changes(read_fs: AsyncVirtualFileSystem) -> None:
    await read_fs.add_mount(_MutatingOpenPosturesStorage(read_fs), "/mut", authority=SYSTEM)
    with pytest.raises(RuntimeError, match="topology changed"):
        await serve(read_fs, transport="http", token_verifier=verifier(), allow_open=True)


# ---------------------------------------------------------------------------
# HTTP auth, actor derivation, and anonymous gate
# ---------------------------------------------------------------------------


@dataclass
class _AuthEdgeEnv:
    fs: AsyncVirtualFileSystem
    app: Any
    verifier: CallbackVerifier
    seen_authorities: list[Authority]


@pytest.fixture
async def auth_edge(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[_AuthEdgeEnv]:
    """HTTP app with callback verifier, client mapper, and spied storage authorities."""
    assert (await read_fs.write(path="/open.md", content="hello", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "bob", "read", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "svc-bot", "read", authority=SYSTEM)).success

    seen_authorities: list[Authority] = []
    orig_call_storage = read_fs._call_storage

    async def spy_call_storage(mount: Any, op: Any, answer: Any, *, authority: Any = None, **kwargs: Any) -> Any:
        assert authority is not None and not authority.is_system
        seen_authorities.append(authority)
        return await orig_call_storage(mount, op, answer, authority=authority, **kwargs)

    monkeypatch.setattr(read_fs, "_call_storage", spy_call_storage)

    async def handle_token(tok: str) -> Any:
        claims_by_tok: dict[str, Any] = {
            "tok-alice-default": {"sub": "alice"},
            "tok-alice-client": {"sub": "alice", "client_id": "ide-ext"},
            "tok-alice-act": {"sub": "alice", "act": {"sub": "service:delegated", "kind": "service"}},
            "tok-svc-direct": {"sub": "svc-bot", "kind": "service", "scope": "vfs:attest"},
            "tok-bad-sub": {"sub": "system"},
            "tok-bad-cid": {"sub": "alice", "client_id": "group:evil"},
            "tok-mapper-boom": {"sub": "alice", "client_id": "boom"},
            "tok-mapper-reserved": {"sub": "alice", "client_id": "badmap"},
            "tok-verifier-nonmap": "not-a-mapping",
        }
        if tok == "tok-verifier-boom":
            raise RuntimeError("secret-db-password")
        return claims_by_tok.get(tok, classified(ErrorKind.unauthenticated))

    def map_client(cid: str) -> str:
        if cid == "boom":
            raise RuntimeError("mapper-secret")
        if cid == "badmap":
            return "system"
        return f"service:mapped:{cid}"

    cb_verifier = CallbackVerifier(handle_token)
    app = await http_app(read_fs, HttpTransport(token_verifier=cb_verifier, actor_for_client=map_client))
    yield _AuthEdgeEnv(fs=read_fs, app=app, verifier=cb_verifier, seen_authorities=seen_authorities)


async def test_http_missing_authorization_returns_401(auth_edge: _AuthEdgeEnv) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        resp = await client.post("/mcp/verbs", json=TOOLS_LIST_BODY, headers=BASE_RPC_HEADERS)
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"
    assert resp.json()["error"]["kind"] == "vfs.unauthenticated"
    assert auth_edge.verifier.calls == []
    assert auth_edge.seen_authorities == []


@pytest.mark.parametrize(
    "bad_auth",
    ["Basic abc", "Bearer", "Bearer ", "Bearer a b", "Bearer  tok", "Bearer tok\t1"],
    ids=["basic", "bare-bearer", "trailing-space", "extra-token", "double-space", "tab-in-token"],
)
async def test_http_malformed_bearer_header_returns_401(auth_edge: _AuthEdgeEnv, bad_auth: str) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        resp = await client.post(
            "/mcp/verbs", json=TOOLS_LIST_BODY, headers={**BASE_RPC_HEADERS, "Authorization": bad_auth}
        )
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"
    assert auth_edge.verifier.calls == []
    assert auth_edge.seen_authorities == []


async def test_http_duplicate_authorization_headers_return_401(auth_edge: _AuthEdgeEnv) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        resp = await client.post(
            "/mcp/verbs",
            json=TOOLS_LIST_BODY,
            headers=[
                *list(BASE_RPC_HEADERS.items()),
                ("Authorization", "Bearer tok-alice-default"),
                ("Authorization", "Bearer tok-alice-client"),
            ],
        )
    assert resp.status_code == 401
    assert auth_edge.verifier.calls == []
    assert auth_edge.seen_authorities == []


async def test_http_rejected_token_returns_401(auth_edge: _AuthEdgeEnv) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        resp = await client.post(
            "/mcp/verbs", json=TOOLS_LIST_BODY, headers={**BASE_RPC_HEADERS, "Authorization": "Bearer unknown-tok"}
        )
    assert resp.status_code == 401
    assert auth_edge.verifier.calls == ["unknown-tok"]
    assert auth_edge.seen_authorities == []


@pytest.mark.parametrize("tok", ["tok-bad-sub", "tok-bad-cid"], ids=["reserved-sub", "reserved-client-id"])
async def test_http_invalid_token_identity_returns_400(auth_edge: _AuthEdgeEnv, tok: str) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        resp = await client.post(
            "/mcp/verbs", json=TOOLS_LIST_BODY, headers={**BASE_RPC_HEADERS, "Authorization": f"Bearer {tok}"}
        )
    assert resp.status_code == 400
    assert resp.json()["error"]["kind"] == "vfs.invalid"
    assert auth_edge.seen_authorities == []


@pytest.mark.parametrize(
    "tok",
    ["tok-verifier-boom", "tok-verifier-nonmap", "tok-mapper-boom", "tok-mapper-reserved"],
)
async def test_http_auth_internal_error_returns_500_without_leaks(auth_edge: _AuthEdgeEnv, tok: str) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        resp = await client.post(
            "/mcp/verbs", json=TOOLS_LIST_BODY, headers={**BASE_RPC_HEADERS, "Authorization": f"Bearer {tok}"}
        )
    assert resp.status_code == 500
    assert "secret" not in resp.text and "system" not in resp.text and tok not in resp.text
    assert auth_edge.seen_authorities == []


async def test_http_legacy_session_isolates_interleaved_authorities(auth_edge: _AuthEdgeEnv) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        # A session serves only its opener's subjects and actor, so each token's calls interleave on its own.
        tokens = ("tok-alice-default", "tok-alice-client", "tok-alice-act", "tok-svc-direct")
        session_ids = {
            tok: await _init_http_session(client, "/mcp/verbs", headers={"Authorization": f"Bearer {tok}"})
            for tok in tokens
        }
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
            auth_edge.seen_authorities.clear()
            r_call = await _post_rpc(
                client,
                "/mcp/verbs",
                "tools/call",
                {"name": "stat", "arguments": {"path": "/open.md"}},
                headers={"MCP-Session-Id": session_ids[tok], "Authorization": f"Bearer {tok}"},
                req_id=idx,
            )
            assert r_call.status_code == 200
            assert len(auth_edge.seen_authorities) == 1
            got = auth_edge.seen_authorities[0]
            assert got.subject_names == exp_subs
            assert got.actor == exp_actor
            assert got.provenance == exp_prov
            if exp_subs == ("alice",):
                assert got.actor != Principal("alice")


async def test_http_legacy_session_rejects_unauthenticated_followup(auth_edge: _AuthEdgeEnv) -> None:
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        session_id = await _init_http_session(
            client, "/mcp/verbs", headers={"Authorization": "Bearer tok-alice-default"}
        )
        r_unauth = await _post_rpc(
            client,
            "/mcp/verbs",
            "tools/list",
            {},
            headers={"MCP-Session-Id": session_id},
            req_id=99,
        )
    assert r_unauth.status_code == 401


async def test_http_allow_anonymous_admits_missing_header_as_anonymous(auth_edge: _AuthEdgeEnv) -> None:
    anon_app = await http_app(auth_edge.fs, HttpTransport(token_verifier=auth_edge.verifier, allow_anonymous=True))
    async with anon_app.lifespan(), mcp_http_client(anon_app) as client:
        auth_edge.seen_authorities.clear()
        resp = await client.post(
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
            headers={**BASE_RPC_HEADERS, "MCP-Method": "tools/call", "MCP-Name": "stat"},
        )
    assert resp.status_code == 200
    assert auth_edge.seen_authorities == [Authority.anonymous()]


async def test_http_allow_anonymous_rejects_duplicate_authorization(auth_edge: _AuthEdgeEnv) -> None:
    anon_app = await http_app(auth_edge.fs, HttpTransport(token_verifier=auth_edge.verifier, allow_anonymous=True))
    async with anon_app.lifespan(), mcp_http_client(anon_app) as client:
        resp = await client.post(
            "/mcp/verbs",
            json=TOOLS_LIST_BODY,
            headers=[
                *list(BASE_RPC_HEADERS.items()),
                ("Authorization", "Bearer tok-alice-default"),
                ("Authorization", "Bearer tok-alice-default"),
            ],
        )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Tenant non-leakage and anonymous permission ladder
# ---------------------------------------------------------------------------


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
        app = await http_app(fs, HttpTransport(token_verifier=verifier(), allow_anonymous=True))

        async def snapshot_tenant_a() -> dict[str, str]:
            async with _mcp_session(app, "/mcp/verbs", token=tok_a) as sess:
                ls_r = await sess.call_tool("ls", {"path": "/"})
                grep_r = await sess.call_tool("grep", {"pattern": "alpha"})
                search_r = await sess.call_tool("search", {"query": "alpha", "globs_not": list(NO_TOOLS)})
                trav_r = await sess.call_tool("traverse", {"path": "/a/doc.md", "method": "outbound"})
                read_secret = await sess.call_tool("read", {"path": "/b/secret.md"})
                read_missing = await sess.call_tool("read", {"path": "/missing/nope.md"})
            async with _mcp_session(app, "/mcp", token=tok_a) as sess:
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

        async with app.lifespan():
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
            assert before == after
            assert json.loads(after["read_secret"])["errors"][0]["kind"] == "vfs.not_found"
            assert json.loads(after["read_missing"])["errors"][0]["kind"] == "vfs.not_found"
    finally:
        await fs.close()


@pytest.fixture
async def anon_ladder_env() -> AsyncIterator[tuple[AsyncVirtualFileSystem, Any]]:
    """VFS with ``/`` closed, ``/shared`` readable, and ``/b/secret.md`` private under ``allow_anonymous=True``."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/shared", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/shared/public.md", content="common", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/b/secret.md", content="secret", parents=True, authority=SYSTEM)).success
        app = await http_app(fs, HttpTransport(token_verifier=verifier(), allow_anonymous=True))
        yield fs, app
    finally:
        await fs.close()


async def test_anonymous_http_caller_reads_public_file(
    anon_ladder_env: tuple[AsyncVirtualFileSystem, Any],
) -> None:
    _, app = anon_ladder_env
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs") as sess:
        pub = await sess.call_tool("read", {"path": "/shared/public.md"})
    assert pub.is_error is False


async def test_anonymous_http_caller_refused_private_read(
    anon_ladder_env: tuple[AsyncVirtualFileSystem, Any],
) -> None:
    _, app = anon_ladder_env
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs") as sess:
        hidden = await sess.call_tool("read", {"path": "/b/secret.md"})
    assert hidden.is_error is True and hidden.structured_content is not None
    assert hidden.structured_content["errors"][0]["kind"] == "vfs.unauthenticated"


async def test_anonymous_http_caller_refused_write(
    anon_ladder_env: tuple[AsyncVirtualFileSystem, Any],
) -> None:
    fs, app = anon_ladder_env
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs") as sess:
        write_refused = await sess.call_tool("write", {"path": "/root_write.md", "content": "nope"})
    assert write_refused.is_error is True and write_refused.structured_content is not None
    assert write_refused.structured_content["errors"][0]["kind"] == "vfs.unauthenticated"
    assert not (await fs.stat("/root_write.md", authority=SYSTEM)).success


# ---------------------------------------------------------------------------
# Dual endpoints and tool filtering
# ---------------------------------------------------------------------------


@pytest.fixture
async def dual_endpoint_env() -> AsyncIterator[tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str]]:
    """Standard two-endpoint HTTP app seeded with ``/hello.txt`` and an ``alice`` token."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/hello.txt", content="hi", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        app = await http_app(fs, HttpTransport(token_verifier=verifier()))
        tok = sign(lawful_claims(sub="alice"))
        yield storage, fs, app, tok
    finally:
        await fs.close()


async def test_cli_endpoint_lists_only_cli_tool(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
) -> None:
    _, _, app, tok = dual_endpoint_env
    async with (
        app.lifespan(),
        mcp_http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
        streamable_http_client("http://127.0.0.1:8000/mcp", http_client=hc) as (read_s, write_s),
        ClientSession(read_s, write_s) as sess,
    ):
        init = await sess.initialize()
        assert init.capabilities.resources is None
        cli_tools = await sess.list_tools()
    assert [tool.name for tool in cli_tools.tools] == ["cli"]


async def test_cli_endpoint_rejects_verb_call(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
) -> None:
    _, _, app, tok = dual_endpoint_env
    async with app.lifespan(), _mcp_session(app, "/mcp", token=tok) as sess:
        with pytest.raises(MCPError) as exc_info:
            await sess.call_tool("read", {"path": "/hello.txt"})
    assert exc_info.value.code == -32602


@pytest.mark.parametrize("method", ["list_resources", "list_resource_templates", "read_resource"])
async def test_cli_endpoint_rejects_resource_methods(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
    method: str,
) -> None:
    _, _, app, tok = dual_endpoint_env
    async with app.lifespan(), _mcp_session(app, "/mcp", token=tok) as sess:
        with pytest.raises(MCPError) as exc_info:
            await _call_resource_method(sess, method)
    assert exc_info.value.code == -32601


async def test_verbs_endpoint_lists_sorted_agent_ops(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
) -> None:
    _, _, app, tok = dual_endpoint_env
    async with (
        app.lifespan(),
        mcp_http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
        streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
        ClientSession(read_s, write_s) as sess,
    ):
        init = await sess.initialize()
        assert init.capabilities.resources is None
        verbs_list = await sess.list_tools()
    names = [tool.name for tool in verbs_list.tools]
    assert names == sorted(names)
    assert len(names) == 23
    assert "exec" in names
    assert "cli" not in names
    assert not (set(names) & set(DEVELOPER_OPS))


@pytest.mark.parametrize("forbidden", ["cli", "destroy", "set_posture", "nonexistent"])
async def test_verbs_endpoint_rejects_forbidden_tools(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
    forbidden: str,
) -> None:
    _, _, app, tok = dual_endpoint_env
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
        with pytest.raises(MCPError) as exc_info:
            await sess.call_tool(forbidden, {})
    assert exc_info.value.code == -32602


@pytest.mark.parametrize("method", ["list_resources", "list_resource_templates", "read_resource"])
async def test_verbs_endpoint_rejects_resource_methods(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
    method: str,
) -> None:
    _, _, app, tok = dual_endpoint_env
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
        with pytest.raises(MCPError) as exc_info:
            await _call_resource_method(sess, method)
    assert exc_info.value.code == -32601


async def test_verbs_endpoint_reflects_mounted_exec_capability(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
) -> None:
    _, fs, app, tok = dual_endpoint_env
    async with app.lifespan():
        await fs.update_mount("/", deny_ops={"exec"}, authority=SYSTEM)
        async with _mcp_session(app, "/mcp/verbs", token=tok) as sess:
            verbs_22 = await sess.list_tools()
        assert len(verbs_22.tools) == 22
        assert "exec" not in [tool.name for tool in verbs_22.tools]

        await fs.update_mount("/", deny_ops=(), authority=SYSTEM)
        async with _mcp_session(app, "/mcp/verbs", token=tok) as sess:
            verbs_23 = await sess.list_tools()
        assert len(verbs_23.tools) == 23
        assert "exec" in [tool.name for tool in verbs_23.tools]


async def test_verbs_endpoint_withholds_search_on_generic_dialect(
    dual_endpoint_env: tuple[InMemoryStorage, AsyncVirtualFileSystem, Any, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage, fs, app, tok = dual_endpoint_env
    monkeypatch.setattr(storage._host, "_profile", GENERIC)
    await fs.update_mount("/", refresh_caps=True, authority=SYSTEM)
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
        verbs_22 = await sess.list_tools()
    assert len(verbs_22.tools) == 22
    assert "search" not in [tool.name for tool in verbs_22.tools]


async def test_tools_cli_selection_empties_verbs_endpoint(read_fs: AsyncVirtualFileSystem) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier(), tools="cli"))
    async with (
        app.lifespan(),
        mcp_http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
        streamable_http_client("http://127.0.0.1:8000/mcp/verbs", http_client=hc) as (read_s, write_s),
        ClientSession(read_s, write_s) as sess,
    ):
        init = await sess.initialize()
        assert init.capabilities.resources is None
        assert (await sess.list_tools()).tools == []


async def test_tools_verbs_selection_closes_the_cli_endpoint(read_fs: AsyncVirtualFileSystem) -> None:
    """Guards a server told to serve the verbs alone that still runs shell lines at ``/mcp``, listed or not."""
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier(), tools="verbs"))
    async with app.lifespan():
        async with _mcp_session(app, "/mcp", token=tok) as sess:
            assert (await sess.list_tools()).tools == []
            with pytest.raises(MCPError) as exc_info:
                await sess.call_tool("cli", {"line": "echo ran > /ran.txt"})
        assert exc_info.value.code == -32602
        async with _mcp_session(app, "/mcp/verbs", token=tok) as sess:
            assert "write" in [tool.name for tool in (await sess.list_tools()).tools]
    assert [error.kind for error in (await read_fs.stat("/ran.txt", authority=SYSTEM)).errors] == [ErrorKind.not_found]


@pytest.mark.parametrize("endpoint", ["/mcp", "/mcp/verbs"])
async def test_empty_tools_selection_empties_both_endpoints(
    read_fs: AsyncVirtualFileSystem,
    endpoint: str,
) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier(), tools=frozenset()))
    async with (
        app.lifespan(),
        mcp_http_client(app, headers={"Authorization": f"Bearer {tok}"}) as hc,
        streamable_http_client(f"http://127.0.0.1:8000{endpoint}", http_client=hc) as (read_s, write_s),
        ClientSession(read_s, write_s) as sess,
    ):
        init = await sess.initialize()
        assert init.capabilities.resources is None
        assert (await sess.list_tools()).tools == []


async def test_subset_tools_selection_filters_verbs_endpoint(read_fs: AsyncVirtualFileSystem) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    tok = sign(lawful_claims(sub="alice"))
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier(), tools=frozenset({"read", "stat"})))
    async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
        assert [tool.name for tool in (await sess.list_tools()).tools] == ["read", "stat"]


# ---------------------------------------------------------------------------
# Disconnect cancellation and mutation shielding
# ---------------------------------------------------------------------------


async def test_disconnect_cancels_in_flight_read(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    assert (await read_fs.write(path="/slow.txt", content="hi", authority=SYSTEM)).success

    read_entered = asyncio.Event()
    read_cancelled = asyncio.Event()

    async def slow_read(*_args: Any, **_kwargs: Any) -> Any:
        read_entered.set()
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            read_cancelled.set()
            raise

    monkeypatch.setattr(read_fs, "read", slow_read)
    verbs_server = _build_server(
        read_fs,
        surface="verbs",
        selection="verbs",
        transport="stdio",
        stdio_auth=RequestAuth(authority=_resolve_stdio_authority(ALICE)),
        budgets=DEFAULT_BUDGETS,
        tracker=_MutationTracker(),
    )
    c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
    s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)
    srv_task = asyncio.create_task(verbs_server.run(c2s_recv, s2c_send, verbs_server.create_initialization_options()))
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


async def test_disconnect_shields_admitted_write_mutation(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    write_entered = asyncio.Event()
    release_write = asyncio.Event()
    write_commits = 0
    orig_write = read_fs.write

    async def gated_write(*args: Any, **kwargs: Any) -> Any:
        nonlocal write_commits
        write_entered.set()
        await release_write.wait()
        res = await orig_write(*args, **kwargs)
        write_commits += 1
        return res

    monkeypatch.setattr(read_fs, "write", gated_write)
    tracker = _MutationTracker()
    verbs_server = _build_server(
        read_fs,
        surface="verbs",
        selection="verbs",
        transport="stdio",
        stdio_auth=RequestAuth(authority=_resolve_stdio_authority(ALICE)),
        budgets=DEFAULT_BUDGETS,
        tracker=tracker,
    )
    c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
    s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)
    srv_task = asyncio.create_task(verbs_server.run(c2s_recv, s2c_send, verbs_server.create_initialization_options()))
    async with ClientSession(cast("Any", s2c_recv), cast("Any", c2s_send)) as sess:
        await sess.initialize()
        write_call = asyncio.create_task(sess.call_tool("write", {"path": "/shielded.txt", "content": "kept"}))
        await write_entered.wait()
        srv_task.cancel()
        write_call.cancel()
        release_write.set()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await srv_task
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await write_call
    await tracker.drain()
    assert write_commits == 1
    assert (await read_fs.stat("/shielded.txt", authority=SYSTEM)).success


async def test_disconnect_shields_admitted_cli_mutation(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    write_entered = asyncio.Event()
    release_write = asyncio.Event()
    write_commits = 0
    orig_write = read_fs.write

    async def gated_write(*args: Any, **kwargs: Any) -> Any:
        nonlocal write_commits
        write_entered.set()
        await release_write.wait()
        res = await orig_write(*args, **kwargs)
        write_commits += 1
        return res

    monkeypatch.setattr(read_fs, "write", gated_write)
    tracker = _MutationTracker()
    cli_server = _build_server(
        read_fs,
        surface="cli",
        selection="cli",
        transport="stdio",
        stdio_auth=RequestAuth(authority=_resolve_stdio_authority(ALICE)),
        budgets=DEFAULT_BUDGETS,
        tracker=tracker,
    )
    c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
    s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)
    srv_task = asyncio.create_task(cli_server.run(c2s_recv, s2c_send, cli_server.create_initialization_options()))
    async with ClientSession(cast("Any", s2c_recv), cast("Any", c2s_send)) as sess:
        await sess.initialize()
        cli_call = asyncio.create_task(sess.call_tool("cli", {"line": "echo ok > /cli_shielded.txt"}))
        await write_entered.wait()
        srv_task.cancel()
        cli_call.cancel()
        release_write.set()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await srv_task
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await cli_call
    await tracker.drain()
    assert write_commits == 1
    assert (await read_fs.stat("/cli_shielded.txt", authority=SYSTEM)).success
    assert len(read_fs.mounts()) == 1


# ---------------------------------------------------------------------------
# Live stdio and HTTP serve
# ---------------------------------------------------------------------------


def test_resolve_stdio_authority_preserves_anonymous() -> None:
    assert _resolve_stdio_authority(Authority.anonymous()) == Authority.anonymous()


def test_resolve_stdio_authority_preserves_service_actor() -> None:
    custom_svc = Authority.on_behalf_of({ALICE_USER}, actor=SVC_ACTOR)
    assert _resolve_stdio_authority(custom_svc) == custom_svc


def test_resolve_stdio_authority_wraps_user_with_default_actor() -> None:
    wrapped = _resolve_stdio_authority(ALICE)
    assert wrapped.actor == MCP_DEFAULT_ACTOR and wrapped.subjects == frozenset({ALICE_USER})


async def test_stdio_serve_dispatches_cli(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await read_fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

    c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
    s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)

    @contextlib.asynccontextmanager
    async def fake_stdio() -> Any:
        yield c2s_recv, s2c_send

    monkeypatch.setattr(serve_mod, "stdio_server", fake_stdio)
    stdio_task = asyncio.create_task(serve(read_fs, transport="stdio", authority=ALICE, tools="cli"))
    async with ClientSession(cast("Any", s2c_recv), cast("Any", c2s_send)) as sess:
        init = await sess.initialize()
        assert init.capabilities.resources is None
        assert [tool.name for tool in (await sess.list_tools()).tools] == ["cli"]
        out = await sess.call_tool("cli", {"line": "cat /a.txt"})
    await c2s_send.aclose()
    await stdio_task
    assert out.is_error is False and out.structured_content is not None
    assert out.structured_content["stdout"] == "hello"


@pytest.mark.parametrize("method", ["list_resources", "list_resource_templates", "read_resource"])
async def test_stdio_serve_rejects_resource_methods(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    assert (await read_fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success

    c2s_send, c2s_recv = anyio.create_memory_object_stream[SessionMessage | Exception](16)
    s2c_send, s2c_recv = anyio.create_memory_object_stream[SessionMessage](16)

    @contextlib.asynccontextmanager
    async def fake_stdio() -> Any:
        yield c2s_recv, s2c_send

    monkeypatch.setattr(serve_mod, "stdio_server", fake_stdio)
    stdio_task = asyncio.create_task(serve(read_fs, transport="stdio", authority=ALICE, tools="cli"))
    async with ClientSession(cast("Any", s2c_recv), cast("Any", c2s_send)) as sess:
        await sess.initialize()
        with pytest.raises(MCPError) as exc_info:
            await _call_resource_method(sess, method, uri="vfs:///a.txt")
    await c2s_send.aclose()
    await stdio_task
    assert exc_info.value.code == -32601


async def test_live_http_serve_rejects_hostile_host_header(read_fs: AsyncVirtualFileSystem) -> None:
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    port = free_port()
    tok = sign(lawful_claims(sub="alice"))
    http_task = asyncio.create_task(
        serve(read_fs, transport="http", token_verifier=verifier(), host="127.0.0.1", port=port)
    )
    try:
        url = f"http://127.0.0.1:{port}"
        async with httpx2.AsyncClient() as hc:
            await _wait_for_http_ready(hc, url)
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
    finally:
        http_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await http_task


async def test_live_http_serve_dispatches_verb_read(read_fs: AsyncVirtualFileSystem) -> None:
    assert (await read_fs.write(path="/a.txt", content="hello", authority=SYSTEM)).success
    assert (await read_fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
    port = free_port()
    tok = sign(lawful_claims(sub="alice"))
    http_task = asyncio.create_task(
        serve(read_fs, transport="http", token_verifier=verifier(), host="127.0.0.1", port=port)
    )
    try:
        url = f"http://127.0.0.1:{port}"
        async with httpx2.AsyncClient() as hc:
            await _wait_for_http_ready(hc, url)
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
    assert (await read_fs.stat("/a.txt", authority=SYSTEM)).success


# ---------------------------------------------------------------------------
# Edge helpers and missing extra
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw", [b"Bearer \xff\xfe", b"Bearer \x00tok", b"Bearer tok\x7f"])
def test_parse_bearer_rejects_non_ascii_or_control_bytes(raw: bytes) -> None:
    assert serve_mod._parse_bearer(raw) is None


def test_admits_cli_returns_false_for_verbs_selection() -> None:
    assert serve_mod._admits_cli("verbs") is False


def test_security_settings_disabled_for_non_loopback_host() -> None:
    assert serve_mod._security_settings_for("0.0.0.0") is None


def test_security_settings_enabled_for_loopback_host_case_insensitively() -> None:
    loopback_sec = serve_mod._security_settings_for("LOCALHOST")
    assert loopback_sec is not None and loopback_sec.enable_dns_rebinding_protection is True
    assert "localhost" in loopback_sec.allowed_hosts and "127.0.0.1" in loopback_sec.allowed_hosts
    assert "[::1]" in loopback_sec.allowed_hosts and "http://localhost" in loopback_sec.allowed_origins


def test_request_auth_raises_internal_error_when_missing() -> None:
    class _FakeCtx:
        request = None

    with pytest.raises(MCPError) as exc_info:
        serve_mod._request_auth_for(cast("Any", _FakeCtx()), stdio_auth=None)
    assert exc_info.value.code == -32603


class _ScopedCtx:
    """A handler context whose request carries *scope*, the shape the SDK hands an HTTP handler."""

    def __init__(self, scope: dict[str, object]) -> None:
        self.request = type("_Request", (), {"scope": scope})()


def test_request_auth_refuses_a_request_the_middleware_did_not_mark() -> None:
    with pytest.raises(MCPError) as exc_info:
        serve_mod._request_auth_for(cast("Any", _ScopedCtx({})), stdio_auth=None)
    assert exc_info.value.code == -32603


def test_request_auth_reads_the_requests_own_authority() -> None:
    req_auth = RequestAuth(authority=ALICE)
    ctx = _ScopedCtx({"vfs.mcp.request_auth": req_auth})
    assert serve_mod._request_auth_for(cast("Any", ctx), stdio_auth=None) is req_auth


async def test_http_auth_middleware_forwards_non_http_scope(read_fs: AsyncVirtualFileSystem) -> None:
    async def handle(_tok: str) -> dict[str, object]:
        return {"sub": "alice"}

    app = await http_app(read_fs, HttpTransport(token_verifier=CallbackVerifier(handle), tools="cli"))
    seen_scopes: list[str] = []

    async def fake_inner(scope: Any, _receive: Any, _send: Any) -> None:
        seen_scopes.append(scope["type"])

    app._app = cast("Any", fake_inner)
    await cast("Any", app)({"type": "lifespan"}, None, None)
    assert seen_scopes == ["lifespan"]


@pytest.mark.parametrize("path", ["/mcp/", "/mcp/verbs/"])
async def test_http_endpoints_return_404_on_trailing_slash(
    read_fs: AsyncVirtualFileSystem,
    path: str,
) -> None:
    async def handle(_tok: str) -> dict[str, object]:
        return {"sub": "alice"}

    app = await http_app(read_fs, HttpTransport(token_verifier=CallbackVerifier(handle), tools="cli"))
    async with app.lifespan(), mcp_http_client(app, headers={"Authorization": "Bearer any-tok"}) as hc:
        resp = await hc.post(f"http://127.0.0.1:8000{path}", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert resp.status_code == 404


async def test_http_client_id_without_mapper_becomes_service_actor(read_fs: AsyncVirtualFileSystem) -> None:
    assert (await read_fs.grant("/", "alice", "read", authority=SYSTEM)).success

    async def handle(_tok: str) -> dict[str, object]:
        return {"sub": "alice", "client_id": "raw-client-service"}

    app = await http_app(read_fs, HttpTransport(token_verifier=CallbackVerifier(handle), tools="cli"))
    async with app.lifespan(), _mcp_session(app, "/mcp", token="any-tok") as sess:
        out = await sess.call_tool("cli", {"line": "whoami"})
    assert out.is_error is False and out.structured_content is not None
    assert out.structured_content["stdout"] == "raw-client-service\n"


async def test_http_service_token_ignores_client_id_without_calling_mapper(
    read_fs: AsyncVirtualFileSystem,
) -> None:
    assert (await read_fs.grant("/", "svc-worker", "read", authority=SYSTEM)).success
    mapper_calls: list[str] = []

    async def handle(_tok: str) -> dict[str, object]:
        return {"sub": "svc-worker", "kind": "service", "client_id": "system"}

    def fail_if_called(cid: str) -> str:
        mapper_calls.append(cid)
        raise RuntimeError("must not be invoked for kind=service")

    svc_app = await http_app(
        read_fs,
        HttpTransport(token_verifier=CallbackVerifier(handle), tools="cli", actor_for_client=fail_if_called),
    )
    async with svc_app.lifespan(), _mcp_session(svc_app, "/mcp", token="svc-tok") as sess:
        out = await sess.call_tool("cli", {"line": "whoami"})
    assert out.is_error is False and out.structured_content is not None
    assert out.structured_content["stdout"] == "svc-worker\n"
    assert mapper_calls == []


async def test_mutation_tracker_drain_waits_for_pending_task() -> None:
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


def test_validate_tools_normalizes_collection_to_frozenset() -> None:
    assert serve_mod._validate_tools(["read", "stat"], transport="http") == frozenset({"read", "stat"})


def test_missing_mcp_extra_raises_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    spec = importlib.util.spec_from_file_location("vfs_mcp_serve_without_extra", serve_mod.__file__)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        spec.loader.exec_module(importlib.util.module_from_spec(spec))


# ---------------------------------------------------------------------------
# Request-local attestation
# ---------------------------------------------------------------------------


@dataclass
class _AttestEnv:
    fs: AsyncVirtualFileSystem
    app_strict: Any
    app_anon: Any
    verify_calls: list[str]
    read_calls: list[int]
    bridge_tok: str
    unscoped_svc_tok: str
    user_tok: str
    bad_id_tok: str


@pytest.fixture
async def attest_env(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[_AttestEnv]:
    """Attestation fixture with room1, room2, bridge files, spied verifier, and spied ``fs.read``."""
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
        for user in ("a", "b", "c", "d", "bridge"):
            assert (await fs.grant("/bin", user, "read", authority=SYSTEM)).success

        real_verifier = verifier()
        verify_calls: list[str] = []

        async def _spy_verify(tok: str) -> Any:
            verify_calls.append(tok)
            return await real_verifier.verify_token(tok)

        spy_verifier = CallbackVerifier(_spy_verify)
        app_strict = await http_app(fs, HttpTransport(token_verifier=spy_verifier))
        app_anon = await http_app(fs, HttpTransport(token_verifier=spy_verifier, allow_anonymous=True))

        read_calls: list[int] = []
        orig_read = fs.read

        async def _spy_read(*args: Any, **kwargs: Any) -> Any:
            read_calls.append(1)
            return await orig_read(*args, **kwargs)

        monkeypatch.setattr(fs, "read", _spy_read)

        yield _AttestEnv(
            fs=fs,
            app_strict=app_strict,
            app_anon=app_anon,
            verify_calls=verify_calls,
            read_calls=read_calls,
            bridge_tok=sign(
                lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE, members=["ignored"])
            ),
            unscoped_svc_tok=sign(lawful_claims(sub="other-svc", kind="service")),
            user_tok=sign(lawful_claims(sub="a", scope=ATTEST_MEMBERS_SCOPE)),
            bad_id_tok=sign(lawful_claims(sub="system", kind="service", scope=ATTEST_MEMBERS_SCOPE)),
        )
    finally:
        await fs.close()


async def test_attestation_absent_bearer_returns_401(attest_env: _AttestEnv) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            "tools/call",
            {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
            headers={"Mcp-Session-Id": sid},
        )
    assert resp.status_code == 401 and resp.headers.get("www-authenticate") == "Bearer"
    assert attest_env.read_calls == []


async def test_attestation_invalid_identity_bearer_returns_400(attest_env: _AttestEnv) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            "tools/call",
            {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
            headers={"Authorization": f"Bearer {attest_env.bad_id_tok}", "Mcp-Session-Id": sid},
        )
    assert resp.status_code == 400 and resp.json()["error"]["kind"] == "vfs.invalid"
    assert attest_env.read_calls == []


async def test_attestation_anonymous_caller_returns_unauthenticated_rpc_error(attest_env: _AttestEnv) -> None:
    async with attest_env.app_anon.lifespan(), mcp_http_client(attest_env.app_anon) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs")
        resp = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a"]}},
                headers={"Mcp-Session-Id": sid},
            )
        )
    assert resp["error"]["code"] == -32602
    assert resp["error"]["data"] == {"kind": "vfs.unauthenticated"}
    assert attest_env.read_calls == []


@pytest.mark.parametrize("token_attr", ["unscoped_svc_tok", "user_tok"], ids=["unscoped-service", "user-with-scope"])
async def test_attestation_ineligible_caller_returns_permission_denied(
    attest_env: _AttestEnv,
    token_attr: str,
) -> None:
    tok = getattr(attest_env, token_attr)
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            "tools/call",
            {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["secret-u"]}},
            headers={"Authorization": f"Bearer {tok}", "Mcp-Session-Id": sid},
        )
    body = _extract_jsonrpc(resp)
    assert body["error"]["code"] == -32602
    assert body["error"]["data"] == {"kind": "vfs.permission_denied"}
    assert "secret-u" not in json.dumps(body) and tok not in json.dumps(body)
    assert attest_env.read_calls == []


async def test_attestation_over_max_subjects_returns_budget_exhausted(attest_env: _AttestEnv) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            "tools/call",
            {
                "name": "read",
                "arguments": {"path": "/room1.txt"},
                "_meta": {ATTEST_MEMBERS_META_KEY: ["a"] * (MAX_SUBJECTS + 1)},
            },
            headers={"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid},
        )
    body = _extract_jsonrpc(resp)
    assert body["error"]["code"] == -32602
    assert body["error"]["data"] == {"kind": "vfs.budget_exhausted.authority"}
    assert attest_env.read_calls == []


@pytest.mark.parametrize(
    "bad_members",
    [None, [], ["bridge"], ["secret-bad\x00"]],
    ids=["null", "empty", "self-id", "nul-byte"],
)
async def test_attestation_malformed_members_returns_invalid(
    attest_env: _AttestEnv,
    bad_members: Any,
) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            "tools/call",
            {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: bad_members}},
            headers={"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid},
        )
    body = _extract_jsonrpc(resp)
    assert body["error"]["code"] == -32602
    assert body["error"]["data"] == {"kind": "vfs.invalid"}
    assert "secret-bad" not in json.dumps(body)
    assert attest_env.read_calls == []


async def test_attestation_over_stdio_returns_invalid(attest_env: _AttestEnv) -> None:
    stdio_srv = _build_server(
        attest_env.fs,
        surface="cli",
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


async def test_tool_schemas_omit_identity_fields(attest_env: _AttestEnv) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            "tools/list",
            {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
            headers={"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid},
        )
    tools_list = _extract_jsonrpc(resp)["result"]["tools"]
    assert tools_list
    for tool in tools_list:
        props = tool["inputSchema"].get("properties", {})
        assert "members" not in props and "dev.vfs/members" not in props and "authority" not in props


@pytest.mark.parametrize("method", ["resources/list", "resources/templates/list"])
async def test_resource_methods_reject_even_with_attestation_meta(attest_env: _AttestEnv, method: str) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        resp = await _post_rpc(
            hc,
            "/mcp/verbs",
            method,
            {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
            headers={"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid},
        )
    assert _extract_jsonrpc(resp)["error"]["code"] == -32601


async def test_attestation_is_request_local_across_interleaved_calls(
    attest_env: _AttestEnv,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="vfs")
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        hdrs = {"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid}
        attest_env.verify_calls.clear()

        r1 = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/room1.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
                headers=hdrs,
            )
        )
        r2 = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/room2.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["c", "d"]}},
                headers=hdrs,
            )
        )
        r_ord = _extract_jsonrpc(
            await _post_rpc(
                hc, "/mcp/verbs", "tools/call", {"name": "read", "arguments": {"path": "/bridge.txt"}}, headers=hdrs
            )
        )
        r_no_inherit = _extract_jsonrpc(
            await _post_rpc(
                hc, "/mcp/verbs", "tools/call", {"name": "read", "arguments": {"path": "/room1.txt"}}, headers=hdrs
            )
        )

    assert r1["result"]["isError"] is False and r1["result"]["structuredContent"]["rows"][0]["content"] == "r1"
    assert r2["result"]["isError"] is False and r2["result"]["structuredContent"]["rows"][0]["content"] == "r2"
    assert r_ord["result"]["isError"] is False and r_ord["result"]["structuredContent"]["rows"][0]["content"] == "br"
    assert r_no_inherit["result"]["isError"] is True
    assert len(attest_env.verify_calls) == 4
    all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert attest_env.bridge_tok not in all_logs


async def test_attestation_applies_to_cli_endpoint(attest_env: _AttestEnv) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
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
                headers={"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid},
            )
        )
    assert r_cli["result"]["isError"] is False and r_cli["result"]["structuredContent"]["stdout"] == "r1"


async def test_misplaced_members_tool_argument_returns_invalid(attest_env: _AttestEnv) -> None:
    async with attest_env.app_strict.lifespan(), mcp_http_client(attest_env.app_strict) as hc:
        sid = await _init_http_session(hc, "/mcp/verbs", headers={"Authorization": f"Bearer {attest_env.bridge_tok}"})
        r_misplaced = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/room1.txt", "members": ["a", "b"]}},
                headers={"Authorization": f"Bearer {attest_env.bridge_tok}", "Mcp-Session-Id": sid},
            )
        )
    assert r_misplaced["result"]["isError"] is True
    assert r_misplaced["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.invalid"


# ---------------------------------------------------------------------------
# Room meet semantics
# ---------------------------------------------------------------------------


@pytest.fixture
async def room_env() -> AsyncIterator[tuple[AsyncVirtualFileSystem, Any, str]]:
    """VFS + HTTP app seeded with ``/shared.txt`` (granted to a & b) and ``/public/readme.txt``."""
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
        for user in ("a", "b", "bridge"):
            assert (await fs.grant("/bin", user, "read", authority=SYSTEM)).success
        tok = sign(lawful_claims(sub="bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
        app = await http_app(fs, HttpTransport(token_verifier=verifier()))
        yield fs, app, tok
    finally:
        await fs.close()


async def test_room_hides_files_missing_any_member_grant(
    room_env: tuple[AsyncVirtualFileSystem, Any, str],
) -> None:
    fs, app, tok = room_env
    room_ab = {ATTEST_MEMBERS_META_KEY: ["a", "b"]}
    async with app.lifespan(), mcp_http_client(app) as hc:
        base_hdrs = {"Authorization": f"Bearer {tok}"}
        sid = await _init_http_session(hc, "/mcp/verbs", headers=base_hdrs)
        hdrs = {**base_hdrs, "Mcp-Session-Id": sid}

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

        assert (await fs.write(path="/only_a.txt", content="a-secret", authority=SYSTEM)).success
        assert (await fs.write(path="/only_bridge.txt", content="bridge-secret", authority=SYSTEM)).success
        assert (await fs.grant("/only_a.txt", "a", "read", authority=SYSTEM)).success
        assert (await fs.grant("/only_bridge.txt", "bridge", "read", authority=SYSTEM)).success

        ls_after = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {"name": "ls", "arguments": {"path": "/"}, "_meta": room_ab},
                headers=hdrs,
            )
        )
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

    assert [r["path"] for r in ls_after["result"]["structuredContent"]["rows"]] == [
        r["path"] for r in ls_before["result"]["structuredContent"]["rows"]
    ]
    assert {r["path"] for r in ls_after["result"]["structuredContent"]["rows"]} == {
        "/bin",
        "/dev",
        "/mcp",
        "/public",
        "/shared.txt",
        "/trash",
    }
    assert denied_a["result"]["structuredContent"] == missing_a["result"]["structuredContent"]
    assert denied_b["result"]["structuredContent"] == missing_b["result"]["structuredContent"]


async def test_room_reads_shared_file_over_verbs(room_env: tuple[AsyncVirtualFileSystem, Any, str]) -> None:
    _, app, tok = room_env
    async with app.lifespan(), mcp_http_client(app) as hc:
        base_hdrs = {"Authorization": f"Bearer {tok}"}
        sid = await _init_http_session(hc, "/mcp/verbs", headers=base_hdrs)
        res = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {
                    "name": "read",
                    "arguments": {"path": "/shared.txt"},
                    "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]},
                },
                headers={**base_hdrs, "Mcp-Session-Id": sid},
            )
        )
    assert res["result"]["structuredContent"]["rows"][0]["content"] == "shared-body"


async def test_room_reads_shared_file_over_cli(room_env: tuple[AsyncVirtualFileSystem, Any, str]) -> None:
    _, app, tok = room_env
    async with app.lifespan(), mcp_http_client(app) as hc:
        base_hdrs = {"Authorization": f"Bearer {tok}"}
        sid = await _init_http_session(hc, "/mcp", headers=base_hdrs)
        res = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp",
                "tools/call",
                {
                    "name": "cli",
                    "arguments": {"line": "cat /shared.txt"},
                    "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]},
                },
                headers={**base_hdrs, "Mcp-Session-Id": sid},
            )
        )
    assert res["result"]["structuredContent"]["stdout"] == "shared-body"


async def test_room_unseen_member_hides_shared_file(room_env: tuple[AsyncVirtualFileSystem, Any, str]) -> None:
    _, app, tok = room_env
    async with app.lifespan(), mcp_http_client(app) as hc:
        base_hdrs = {"Authorization": f"Bearer {tok}"}
        sid = await _init_http_session(hc, "/mcp/verbs", headers=base_hdrs)
        res = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {
                    "name": "read",
                    "arguments": {"path": "/shared.txt"},
                    "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b", "unseen-c"]},
                },
                headers={**base_hdrs, "Mcp-Session-Id": sid},
            )
        )
    assert res["result"]["isError"] is True
    assert res["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.not_found"


async def test_room_unseen_member_retains_public_file_access(
    room_env: tuple[AsyncVirtualFileSystem, Any, str],
) -> None:
    _, app, tok = room_env
    async with app.lifespan(), mcp_http_client(app) as hc:
        base_hdrs = {"Authorization": f"Bearer {tok}"}
        sid = await _init_http_session(hc, "/mcp/verbs", headers=base_hdrs)
        res = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {
                    "name": "read",
                    "arguments": {"path": "/public/readme.txt"},
                    "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b", "unseen-c"]},
                },
                headers={**base_hdrs, "Mcp-Session-Id": sid},
            )
        )
    assert res["result"]["isError"] is False
    assert res["result"]["structuredContent"]["rows"][0]["content"] == "public-body"


async def test_room_revoking_member_grant_immediately_hides_file(
    room_env: tuple[AsyncVirtualFileSystem, Any, str],
) -> None:
    fs, app, tok = room_env
    assert (await fs.revoke("/shared.txt", "b", authority=SYSTEM)).success
    async with app.lifespan(), mcp_http_client(app) as hc:
        base_hdrs = {"Authorization": f"Bearer {tok}"}
        sid = await _init_http_session(hc, "/mcp/verbs", headers=base_hdrs)
        res = _extract_jsonrpc(
            await _post_rpc(
                hc,
                "/mcp/verbs",
                "tools/call",
                {
                    "name": "read",
                    "arguments": {"path": "/shared.txt"},
                    "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]},
                },
                headers={**base_hdrs, "Mcp-Session-Id": sid},
            )
        )
    assert res["result"]["isError"] is True
    assert res["result"]["structuredContent"]["errors"][0]["kind"] == "vfs.not_found"


# ---------------------------------------------------------------------------
# http_app and transport settings
# ---------------------------------------------------------------------------


async def test_http_app_refuses_open_mount_by_default() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        with pytest.raises(ValueError, match="refusing to serve anonymously writable mount"):
            await http_app(fs, HttpTransport(token_verifier=verifier()))
    finally:
        await fs.close()


async def test_http_app_allows_open_mount_when_enabled() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        allowed = await http_app(fs, HttpTransport(token_verifier=verifier(), allow_open=True))
        assert callable(allowed)
    finally:
        await fs.close()


async def test_http_app_rejects_non_http_transport() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        with pytest.raises(TypeError, match="HttpTransport"):
            await http_app(fs, cast("Any", "not-a-transport"))
        with pytest.raises(TypeError, match="AsyncVirtualFileSystem"):
            await http_app(cast("Any", "not-a-fs"), HttpTransport(token_verifier=verifier()))
    finally:
        await fs.close()


@pytest.mark.parametrize(
    ("factory", "match"),
    [
        (lambda: StdioTransport(authority=SYSTEM), "system"),
        (lambda: StdioTransport(authority=ALICE, tools=["cli", "read"]), "combine 'cli'"),
        (
            lambda: StdioTransport(authority=Authority.on_behalf_of({Principal("alice")}, actor=Principal("bob"))),
            "service actor",
        ),
    ],
    ids=["system-authority", "cli-with-verb", "non-service-actor"],
)
def test_stdio_transport_rejects_invalid_settings(factory: Callable[[], Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        factory()


def test_stdio_transport_rejects_an_authority_that_is_not_one() -> None:
    with pytest.raises(TypeError, match="Authority"):
        StdioTransport(authority=cast("Any", "alice"))


@pytest.mark.parametrize(
    ("factory", "error", "match"),
    [
        (lambda: HttpTransport(token_verifier=cast("Any", "not-a-verifier")), TypeError, "TokenVerifier"),
        (lambda: HttpTransport(token_verifier=verifier(), port=70000), ValueError, "port"),
        (lambda: HttpTransport(token_verifier=verifier(), host="   "), ValueError, "host"),
    ],
    ids=["bad-verifier", "port-out-of-range", "blank-host"],
)
def test_http_transport_rejects_invalid_settings(
    factory: Callable[[], Any], error: type[Exception], match: str
) -> None:
    with pytest.raises(error, match=match):
        factory()


@pytest.mark.parametrize(
    ("host", "expected_literal"),
    [
        ("127.0.0.2", "127.0.0.2"),
        ("127.1", "127.1"),
        ("2130706433", "2130706433"),
        ("0x7f.1", "0x7f.1"),
        ("0177.0.0.1", "0177.0.0.1"),
        ("0:0:0:0:0:0:0:1", "[::1]"),
        ("::ffff:127.0.0.1", "[::ffff:127.0.0.1]"),
        ("localhost.", "localhost."),
        ("[::1]", "[::1]"),
        (" 127.0.0.2 ", "127.0.0.2"),
    ],
)
def test_security_settings_enabled_for_non_canonical_loopback_hosts(host: str, expected_literal: str) -> None:
    sec = serve_mod._security_settings_for(host)
    assert sec is not None and sec.enable_dns_rebinding_protection is True
    assert expected_literal in sec.allowed_hosts
    assert f"http://{expected_literal}" in sec.allowed_origins


@pytest.mark.parametrize("host", ["0.0.0.0", "10.0.0.1", "example.com", "localhost.."])
def test_security_settings_disabled_for_non_loopback_hosts(host: str) -> None:
    assert serve_mod._security_settings_for(host) is None


async def test_non_canonical_loopback_http_app_blocks_dns_rebinding_host_and_origin(
    read_fs: AsyncVirtualFileSystem,
) -> None:
    transport = HttpTransport(token_verifier=verifier(), host="127.0.0.2", allow_anonymous=True)
    app = await http_app(read_fs, transport)
    async with app.lifespan(), mcp_http_client(app) as client:
        bad_host = await client.post(
            "http://127.0.0.2:8000/mcp",
            json=TOOLS_LIST_BODY,
            headers={**BASE_RPC_HEADERS, "Host": "evil.example.com"},
        )
        assert bad_host.status_code == 421
        bad_origin = await client.post(
            "http://127.0.0.2:8000/mcp",
            json=TOOLS_LIST_BODY,
            headers={**BASE_RPC_HEADERS, "Host": "127.0.0.2:8000", "Origin": "http://evil.example.com"},
        )
        assert bad_origin.status_code == 403
        good = await client.post(
            "http://127.0.0.2:8000/mcp",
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
                **BASE_RPC_HEADERS,
                "MCP-Method": "tools/list",
                "Host": "127.0.0.2:8000",
                "Origin": "http://127.0.0.2:8000",
            },
        )
        assert good.status_code == 200


async def test_http_middleware_rejects_oversized_content_length_and_streamed_body(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(serve_mod, "DEFAULT_MAX_REQUEST_BODY_SIZE", 128)
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier(), allow_anonymous=True))
    sent: list[dict[str, Any]] = []
    reads = 0

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def fail_receive() -> dict[str, Any]:
        nonlocal reads
        reads += 1
        return {"type": "http.request", "body": b"x" * 200, "more_body": False}

    # Declared Content-Length past the cap is refused with 413 without reading the body.
    scope_cl = {
        "type": "http",
        "method": "POST",
        "path": "/mcp/verbs",
        "headers": [(b"content-length", b"200")],
    }
    await app(cast("Any", scope_cl), cast("Any", fail_receive), cast("Any", send))
    assert sent[0]["status"] == 413
    assert reads == 0

    # Streamed body without Content-Length past the cap is aborted with 413.
    sent.clear()
    chunks = iter(
        [
            {"type": "http.request", "body": b"a" * 80, "more_body": True},
            {"type": "http.request", "body": b"b" * 80, "more_body": True},
            {"type": "http.request", "body": b"c" * 80, "more_body": False},
        ]
    )
    stream_reads = 0

    async def stream_receive() -> dict[str, Any]:
        nonlocal stream_reads
        stream_reads += 1
        return next(chunks)

    scope_stream = {
        "type": "http",
        "method": "POST",
        "path": "/mcp/verbs",
        "headers": [(b"content-type", b"application/json"), (b"host", b"127.0.0.1:8000")],
    }
    async with app.lifespan():
        await app(cast("Any", scope_stream), cast("Any", stream_receive), cast("Any", send))
    assert sent[0]["status"] == 413
    assert stream_reads == 2


@pytest.mark.parametrize("declared", [b"many", b"\xff"], ids=["not a number", "not ASCII"])
async def test_a_content_length_that_is_no_number_leaves_the_body_bounded_as_it_streams(
    read_fs: AsyncVirtualFileSystem,
    monkeypatch: pytest.MonkeyPatch,
    declared: bytes,
) -> None:
    """Guards the declared-length check: a header it cannot read must not raise, nor lift the bound on the body."""
    monkeypatch.setattr(serve_mod, "DEFAULT_MAX_REQUEST_BODY_SIZE", 128)
    app = await http_app(read_fs, HttpTransport(token_verifier=verifier(), allow_anonymous=True))
    sent: list[dict[str, Any]] = []
    chunks = iter(
        [
            {"type": "http.request", "body": b"a" * 80, "more_body": True},
            {"type": "http.request", "body": b"b" * 80, "more_body": True},
            {"type": "http.request", "body": b"c" * 80, "more_body": False},
        ]
    )
    reads = 0

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def receive() -> dict[str, Any]:
        nonlocal reads
        reads += 1
        return next(chunks)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mcp/verbs",
        "headers": [
            (b"content-length", declared),
            (b"content-type", b"application/json"),
            (b"host", b"127.0.0.1:8000"),
        ],
    }
    async with app.lifespan():
        await app(cast("Any", scope), cast("Any", receive), cast("Any", send))
    assert sent[0]["status"] == 413
    assert reads == 2


async def _init_with_client_info(
    client: Any,
    endpoint: str,
    client_info: dict[str, str],
    *,
    headers: dict[str, str] | None = None,
) -> str:
    resp = await _post_rpc(
        client,
        endpoint,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": client_info,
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


async def _served_call_clients(fs: AsyncVirtualFileSystem) -> list[tuple[str, str | None]]:
    await fs._kernel_store.drain()
    calls = fs._kernel_store.tables.calls

    async def read(transaction: Any) -> list[tuple[str, str | None]]:
        rows = (await transaction.execute(select(calls.c.verb, calls.c.client).order_by(calls.c.call_id))).all()
        return [(str(r[0]), None if r[1] is None else str(r[1])) for r in rows]

    return await fs._kernel_store.query(read)


async def test_a_served_call_names_the_client() -> None:
    """MCP verb and cli tool calls record clientInfo as name/version (or name when version is empty)."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/note.txt", content="hello\n", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    app = await http_app(fs, HttpTransport(token_verifier=verifier(), allow_anonymous=True, allow_open=True))
    async with app.lifespan(), mcp_http_client(app) as client:
        # Standard name/version on /mcp/verbs and /mcp (cli + inner verb).
        verb_sid = await _init_with_client_info(client, "/mcp/verbs", {"name": "claude-code", "version": "1.2.3"})
        resp = await _post_rpc(
            client,
            "/mcp/verbs",
            "tools/call",
            {"name": "read", "arguments": {"path": "/note.txt"}},
            headers={"Mcp-Session-Id": verb_sid},
            req_id=1,
        )
        assert resp.status_code == 200 and not _extract_jsonrpc(resp)["result"]["isError"]

        cli_sid = await _init_with_client_info(client, "/mcp", {"name": "claude-code", "version": "1.2.3"})
        cli_resp = await _post_rpc(
            client,
            "/mcp",
            "tools/call",
            {"name": "cli", "arguments": {"line": "cat /note.txt"}},
            headers={"Mcp-Session-Id": cli_sid},
            req_id=2,
        )
        assert cli_resp.status_code == 200 and not _extract_jsonrpc(cli_resp)["result"]["isError"]

        # Empty version falls back to bare name.
        bare_sid = await _init_with_client_info(client, "/mcp/verbs", {"name": "minimal-client", "version": ""})
        bare_resp = await _post_rpc(
            client,
            "/mcp/verbs",
            "tools/call",
            {"name": "stat", "arguments": {"path": "/note.txt"}},
            headers={"Mcp-Session-Id": bare_sid},
            req_id=3,
        )
        assert bare_resp.status_code == 200 and not _extract_jsonrpc(bare_resp)["result"]["isError"]

    recorded = await _served_call_clients(fs)
    await fs.close()

    # First row is the direct Python setup write (no MCP client).
    assert recorded[0] == ("write", None)
    served = recorded[1:]
    assert ("read", "claude-code/1.2.3") in served
    assert ("cli", "claude-code/1.2.3") in served
    assert ("stat", "minimal-client") in served
    # Every inner verb run by cli inherited claude-code/1.2.3.
    assert sum(1 for verb, label in served if verb == "read" and label == "claude-code/1.2.3") >= 2


async def test_a_client_name_that_is_not_lawful_is_left_null() -> None:
    """An unlawful MCP clientInfo name or version is stored as NULL without failing the served call."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/note.txt", content="ok", authority=SYSTEM)).success
    await fs._kernel_store.drain()

    app = await http_app(fs, HttpTransport(token_verifier=verifier(), allow_anonymous=True, allow_open=True))
    async with app.lifespan(), mcp_http_client(app) as client:
        for idx, info in enumerate(
            [
                {"name": "bad\nclient", "version": "1.0"},
                {"name": "x" * 260, "version": "1"},
                {"name": "", "version": "1.0"},
            ],
            start=1,
        ):
            sid = await _init_with_client_info(client, "/mcp/verbs", info)
            resp = await _post_rpc(
                client,
                "/mcp/verbs",
                "tools/call",
                {"name": "read", "arguments": {"path": "/note.txt"}},
                headers={"Mcp-Session-Id": sid},
                req_id=idx,
            )
            assert resp.status_code == 200 and not _extract_jsonrpc(resp)["result"]["isError"]

    recorded = await _served_call_clients(fs)
    await fs.close()

    assert recorded[1:] == [("read", None), ("read", None), ("read", None)]


# ---------------------------------------------------------------------------
# Part 10: served exec and startup check naming anonymously callable tools
# ---------------------------------------------------------------------------


def _part10_tool(name: str, calls: list[str] | None = None) -> Any:
    @register_tool(name=name)
    def _fn(x: str = "ok") -> str:
        """Sample host tool."""
        if calls is not None:
            calls.append(x)
        return f"{name}:{x}"

    return _fn


def _fs_with_tools(storage: Any = None, *tools: Any) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage() if storage is None else storage)
    for registered in tools:
        fs.add_tool(registered)
    return fs


async def _connect_tools(monkeypatch: pytest.MonkeyPatch, fs: AsyncVirtualFileSystem, *names: str) -> None:
    """Connect a server ``ext`` whose tools are *names*, so a root that keeps no tools still has tools to name."""

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name=n, input_schema={"type": "object"}) for n in names])

    srv = Server("ext", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    await fs.add_mcp("ext", "https://ext.example/mcp")


def _stub_transports(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    started: list[str] = []

    async def _noop_http(*_args: Any, **_kwargs: Any) -> None:
        started.append("http")

    async def _noop_stdio(*_args: Any, **_kwargs: Any) -> None:
        started.append("stdio")

    monkeypatch.setattr(serve_mod, "_serve_http", _noop_http)
    monkeypatch.setattr(serve_mod, "_serve_stdio", _noop_stdio)
    return started


async def test_exec_left_out_of_the_allowlist_is_an_unknown_tool() -> None:
    """When ``tools=`` omits ``exec``, ``/mcp/verbs`` neither lists nor admits calling it."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        app = await http_app(fs, HttpTransport(token_verifier=verifier(), tools={"read", "ls"}))
        tok = sign(lawful_claims(sub="alice"))
        async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
            listed = await sess.list_tools()
            assert [item.name for item in listed.tools] == ["ls", "read"]
            with pytest.raises(MCPError, match="Unknown tool: exec"):
                await sess.call_tool("exec", {"path": "/script.sh"})
    finally:
        await fs.close()


async def test_a_mask_on_the_root_leaves_another_mounts_scripts_running() -> None:
    """Masking ``exec`` on ``/`` still lists ``exec`` when ``/data`` is unmasked, runs ``/data``, and refuses ``/``."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.grant("/", "alice", "read_write", authority=SYSTEM)).success
        assert (await fs.write(path="/root.sh", content="echo from-root\n", executable=True, authority=SYSTEM)).success
        await fs.add_mount(InMemoryStorage(), "/data", posture="read", authority=SYSTEM)
        assert (await fs.grant("/data", "alice", "read_write", authority=SYSTEM)).success
        assert (
            await fs.write(path="/data/ok.sh", content="echo from-data\n", executable=True, authority=SYSTEM)
        ).success
        await fs.update_mount("/", deny_ops=["exec"], authority=SYSTEM)

        app = await http_app(fs, HttpTransport(token_verifier=verifier()))
        tok = sign(lawful_claims(sub="alice"))
        async with app.lifespan(), _mcp_session(app, "/mcp/verbs", token=tok) as sess:
            listed = [item.name for item in (await sess.list_tools()).tools]
            assert "exec" in listed

            ok_reply = await sess.call_tool("exec", {"path": "/data/ok.sh"})
            ok_run = from_call_tool_result(ok_reply, at="exec")
            assert isinstance(ok_run, Run)
            assert ok_run.success and ok_run.exit_code == 0 and ok_run.stdout == "from-data\n"

            denied_reply = await sess.call_tool("exec", {"path": "/root.sh"})
            denied_run = from_call_tool_result(denied_reply, at="exec")
            assert isinstance(denied_run, Run)
            assert not denied_run.success and denied_run.exit_code == 126
            assert [err.kind for err in denied_run.errors] == [ErrorKind.unsupported]
    finally:
        await fs.close()


async def test_a_served_exec_runs_a_stored_script_as_the_request_authority() -> None:
    """Over ``/mcp/verbs``, a stored script runs with request authority, base64 stdin, and hides unreadable."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.grant("/scripts", "alice", "read", authority=SYSTEM)).success
        assert (await fs.grant("/bin", "alice", "read", authority=SYSTEM)).success
        script = "cat\necho warn >&2\nexit 7\n"
        assert (
            await fs.write(path="/scripts/echo.sh", content=script, parents=True, executable=True, authority=SYSTEM)
        ).success

        app = await http_app(fs, HttpTransport(token_verifier=verifier()))
        alice_tok = sign(lawful_claims(sub="alice"))
        bob_tok = sign(lawful_claims(sub="bob"))
        stdin_b64 = base64.b64encode(b"wire stdin\n").decode("ascii")
        async with app.lifespan():
            async with _mcp_session(app, "/mcp/verbs", token=alice_tok) as alice_sess:
                ran_reply = await alice_sess.call_tool("exec", {"path": "/scripts/echo.sh", "stdin": stdin_b64})
                ran = from_call_tool_result(ran_reply, at="exec")
                assert isinstance(ran, Run)
                assert ran.stdout == "wire stdin\n"
                assert ran.stderr == "warn\n"
                assert ran.exit_code == 7

            async with _mcp_session(app, "/mcp/verbs", token=bob_tok) as bob_sess:
                hidden_reply = await bob_sess.call_tool("exec", {"path": "/scripts/echo.sh"})
                missing_reply = await bob_sess.call_tool("exec", {"path": "/scripts/no_such.sh"})
                hidden = from_call_tool_result(hidden_reply, at="exec")
                missing = from_call_tool_result(missing_reply, at="exec")
                assert isinstance(hidden, Run) and isinstance(missing, Run)
                assert hidden.exit_code == missing.exit_code
                assert (
                    [err.kind for err in hidden.errors] == [err.kind for err in missing.errors] == [ErrorKind.not_found]
                )
    finally:
        await fs.close()


async def test_a_served_exec_calls_a_tool_at_read() -> None:
    """Over ``/mcp/verbs``, calling a registered tool refuses ``list`` with 126 and runs once at ``read``."""
    calls: list[str] = []
    fs = _fs_with_tools(None, _part10_tool("run_job", calls))
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.grant("/bin/run_job", "bob", "list", authority=SYSTEM)).success
        assert (await fs.grant("/bin/run_job", "alice", "read", authority=SYSTEM)).success

        app = await http_app(fs, HttpTransport(token_verifier=verifier()))
        alice_tok = sign(lawful_claims(sub="alice"))
        bob_tok = sign(lawful_claims(sub="bob"))
        async with app.lifespan():
            async with _mcp_session(app, "/mcp/verbs", token=bob_tok) as bob_sess:
                denied = from_call_tool_result(
                    await bob_sess.call_tool("exec", {"path": "/bin/run_job", "arguments": {"x": "denied"}}),
                    at="exec",
                )
                assert isinstance(denied, Run)
                assert not denied.success and denied.exit_code == 126
                assert [err.kind for err in denied.errors] == [ErrorKind.permission_denied]
                assert calls == []

            async with _mcp_session(app, "/mcp/verbs", token=alice_tok) as alice_sess:
                ran = from_call_tool_result(
                    await alice_sess.call_tool("exec", {"path": "/bin/run_job", "arguments": {"x": "go"}}),
                    at="exec",
                )
                assert isinstance(ran, Run)
                assert ran.success and ran.exit_code == 0 and ran.stdout == "run_job:go"
                assert calls == ["go"]
    finally:
        await fs.close()


async def test_serve_refuses_each_posture_that_lets_a_nameless_caller_call_a_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Across the posture shapes, ``serve`` refuses open rows and names the tool where anonymous >= read."""
    cases: tuple[tuple[str, tuple[tuple[str, str], ...], bool, bool], ...] = (
        ("default", (), True, True),
        ("root read", (("/", "read"),), True, True),
        ("root read, head contribute", (("/", "read"), ("/bin", "contribute")), True, True),
        ("root read, tool contribute", (("/", "read"), ("/bin/publish", "contribute")), True, True),
        ("root read, tool add", (("/", "read"), ("/bin/publish", "add")), True, True),
        ("root read, meta root read_write", (("/", "read"), ("/.vfs", "read_write")), True, True),
        ("root contribute, head read", (("/", "contribute"), ("/bin", "read")), True, True),
        ("root contribute, head list", (("/", "contribute"), ("/bin", "list")), True, False),
        ("root none, tool read", (("/", "none"), ("/bin/publish", "read")), True, True),
        ("root none, tool list", (("/", "none"), ("/bin/publish", "list")), False, False),
    )

    for label, postures, expects_refusal, expects_named in cases:
        started = _stub_transports(monkeypatch)
        storage = InMemoryStorage()
        fs = _fs_with_tools(storage, _part10_tool("publish"))
        try:
            for target, level in postures:
                if target == "/.vfs":
                    res = await storage.set_posture(path=Path("/.vfs"), posture=cast("Any", level), authority=SYSTEM)
                else:
                    res = await fs.set_posture(target, cast("Any", level), authority=SYSTEM)
                assert res.success, (label, target, res.error_message)

            if expects_refusal:
                with pytest.raises(ValueError) as exc_info:
                    await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
                assert started == [], label
                msg = str(exc_info.value)
                if expects_named:
                    assert (
                        "; a caller with no name could call: /bin/publish; pass allow_open=True to override" in msg
                    ), (
                        label,
                        msg,
                    )
                else:
                    assert "a caller with no name could call" not in msg, (label, msg)
            else:
                await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
                assert started == ["http"], label
        finally:
            await fs.close()


async def test_the_refusal_and_the_warning_read_to_the_letter(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exact wording of refusal and ``allow_open=True`` warning for 1 tool, 3 sorted tools, and 0 callable tools."""
    _stub_transports(monkeypatch)

    # 1 open tool
    fs_one = _fs_with_tools(None, _part10_tool("alpha"))
    try:
        with pytest.raises(ValueError) as exc_one:
            await serve(fs_one, transport="http", token_verifier=verifier(), allow_open=False)
        assert (
            str(exc_one.value) == "refusing to serve anonymously writable mount(s): / (/=read_write); "
            "a caller with no name could call: /bin/alpha; pass allow_open=True to override"
        )
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs_one, transport="http", token_verifier=verifier(), allow_open=True)
        msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert msgs == [
            "serving anonymously writable mount / (/=read_write) because allow_open=True",
            "serving tools a caller with no name could call (/bin/alpha) because allow_open=True",
        ]
    finally:
        await fs_one.close()

    # 3 open tools registered out of name order
    fs_three = _fs_with_tools(None, _part10_tool("zeta"), _part10_tool("alpha"), _part10_tool("mid"))
    try:
        with pytest.raises(ValueError) as exc_three:
            await serve(fs_three, transport="http", token_verifier=verifier(), allow_open=False)
        assert (
            str(exc_three.value) == "refusing to serve anonymously writable mount(s): / (/=read_write); "
            "a caller with no name could call: /bin/alpha, /bin/mid, /bin/zeta; pass allow_open=True to override"
        )
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs_three, transport="http", token_verifier=verifier(), allow_open=True)
        msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert msgs == [
            "serving anonymously writable mount / (/=read_write) because allow_open=True",
            "serving tools a caller with no name could call (/bin/alpha, /bin/mid, /bin/zeta) because allow_open=True",
        ]
    finally:
        await fs_three.close()

    # 0 callable tools: refusal matches today's text verbatim
    fs_none = _fs_with_tools(None, _part10_tool("alpha"))
    try:
        assert (await fs_none.set_posture("/", "contribute", authority=SYSTEM)).success
        assert (await fs_none.set_posture("/bin", "list", authority=SYSTEM)).success
        with pytest.raises(ValueError) as exc_none:
            await serve(fs_none, transport="http", token_verifier=verifier(), allow_open=False)
        assert (
            str(exc_none.value)
            == "refusing to serve anonymously writable mount(s): / (/=contribute); pass allow_open=True to override"
        )
    finally:
        await fs_none.close()


async def test_allow_open_logs_every_callable_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``allow_open=True`` logs mount warnings first, then 20 names per record to ``vfs.mcp`` with none dropped."""
    _stub_transports(monkeypatch)
    captured: list[logging.LogRecord] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record)

    handler = _ListHandler(level=logging.WARNING)
    parent_logger = logging.getLogger("vfs.mcp")
    parent_logger.addHandler(handler)
    try:
        # 25 open tools -> 1 mount warning + 2 tool warnings (20 + 5)
        names = [f"t{i:02d}" for i in range(25)]
        fs_25 = _fs_with_tools(None, *(_part10_tool(n) for n in reversed(names)))
        try:
            await serve(fs_25, transport="http", token_verifier=verifier(), allow_open=True)
        finally:
            await fs_25.close()
        assert len(captured) == 3
        assert all(rec.name == "vfs.mcp.serve" for rec in captured)
        assert captured[0].getMessage().startswith("serving anonymously writable mount / ")
        first_20 = ", ".join(f"/bin/{n}" for n in names[:20])
        last_5 = ", ".join(f"/bin/{n}" for n in names[20:])
        assert (
            captured[1].getMessage()
            == f"serving tools a caller with no name could call ({first_20}) because allow_open=True"
        )
        assert (
            captured[2].getMessage()
            == f"serving tools a caller with no name could call ({last_5}) because allow_open=True"
        )

        # 0 registered tools -> mount warning only, 0 tool warnings
        captured.clear()
        fs_empty = AsyncVirtualFileSystem(storage=InMemoryStorage())
        try:
            await serve(fs_empty, transport="http", token_verifier=verifier(), allow_open=True)
        finally:
            await fs_empty.close()
        assert len(captured) == 1
        assert "serving tools" not in captured[0].getMessage()

        # Open posture below read at every tool -> mount warning only, 0 tool warnings
        captured.clear()
        fs_add = _fs_with_tools(None, _part10_tool("alpha"))
        try:
            assert (await fs_add.set_posture("/", "contribute", authority=SYSTEM)).success
            assert (await fs_add.set_posture("/bin/alpha", "list", authority=SYSTEM)).success
            await serve(fs_add, transport="http", token_verifier=verifier(), allow_open=True)
        finally:
            await fs_add.close()
        assert len(captured) == 1
        assert "serving tools" not in captured[0].getMessage()
    finally:
        parent_logger.removeHandler(handler)


async def test_the_serve_check_names_a_tool_readable_by_a_caller_with_no_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``read`` at ``/`` with one host's tool and no writable mount refuses ``serve`` and names the tool."""
    started = _stub_transports(monkeypatch)
    fs = _fs_with_tools(None, _part10_tool("alpha"))
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert tuple(await fs.open_mounts()) == ()
        with pytest.raises(ValueError) as refused:
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        assert str(refused.value) == (
            "refusing to serve; a caller with no name could call: /bin/alpha; pass allow_open=True to override"
        )
        assert started == []
    finally:
        await fs.close()


async def test_the_refusal_holds_twenty_names_and_a_count() -> None:
    """25 open tools produce 20 names and ``, and 5 more`` in the refusal; 20 tools produce no count suffix."""
    names_25 = [f"t{i:02d}" for i in range(25)]
    fs_25 = _fs_with_tools(None, *(_part10_tool(n) for n in names_25))
    try:
        with pytest.raises(ValueError) as exc_25:
            await serve(fs_25, transport="http", token_verifier=verifier(), allow_open=False)
        msg = str(exc_25.value)
        first_20 = ", ".join(f"/bin/{n}" for n in names_25[:20])
        assert f"a caller with no name could call: {first_20}, and 5 more; pass allow_open=True to override" in msg
        assert "/bin/t20" not in msg
    finally:
        await fs_25.close()

    names_20 = names_25[:20]
    fs_20 = _fs_with_tools(None, *(_part10_tool(n) for n in names_20))
    try:
        with pytest.raises(ValueError) as exc_20:
            await serve(fs_20, transport="http", token_verifier=verifier(), allow_open=False)
        msg20 = str(exc_20.value)
        all_20 = ", ".join(f"/bin/{n}" for n in names_20)
        assert f"a caller with no name could call: {all_20}; pass allow_open=True to override" in msg20
        assert "more" not in msg20
    finally:
        await fs_20.close()


@pytest.mark.slow
async def test_the_check_asks_one_rungs_at_for_every_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    """With 10,000 tools under an open head, the check asks one ``rungs_at`` of 10,000 paths and nothing else."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "contribute", authority=SYSTEM)).success
        for i in range(10_000):
            fs.add_tool(_part10_tool(f"tool_{i:05d}"))

        rungs_calls: list[int] = []
        other_calls: list[str] = []
        orig_rungs_at = storage.rungs_at

        async def spy_rungs_at(*, paths: Any, authority: Any = None) -> Rungs:
            rungs_calls.append(len(paths))
            return await orig_rungs_at(paths=paths, authority=authority)

        async def spy_other(name: str, *_args: Any, **_kwargs: Any) -> Any:
            other_calls.append(name)
            raise AssertionError(f"unexpected {name} call")

        monkeypatch.setattr(storage, "rungs_at", spy_rungs_at)
        monkeypatch.setattr(storage, "holds", lambda *a, **kw: spy_other("holds", *a, **kw))
        monkeypatch.setattr(storage, "stat", lambda *a, **kw: spy_other("stat", *a, **kw))
        monkeypatch.setattr(storage, "ls", lambda *a, **kw: spy_other("ls", *a, **kw))

        with pytest.raises(ValueError, match=r", and 9980 more; pass allow_open=True to override"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        assert rungs_calls == [10_000]
        assert other_calls == []
    finally:
        await fs.close()


@pytest.mark.parametrize("allow_open", [False, True], ids=["refuse", "allow-open"])
async def test_a_failed_rungs_at_stops_the_start_even_with_allow_open(
    allow_open: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ``rungs_at`` that raises or returns ``rungs=None`` raises ``RuntimeError`` with or without ``allow_open``."""
    _stub_transports(monkeypatch)

    # Case 1: rungs_at raises
    storage_raise = InMemoryStorage()
    fs_raise = _fs_with_tools(storage_raise, _part10_tool("alpha"))
    try:

        async def boom_rungs(*, paths: Any, authority: Any = None) -> Rungs:
            raise OSError("db connection lost")

        monkeypatch.setattr(storage_raise, "rungs_at", boom_rungs)
        with pytest.raises(
            RuntimeError,
            match=r"failed to inspect the tools a caller with no name could call on mount /: db connection lost",
        ):
            await serve(fs_raise, transport="http", token_verifier=verifier(), allow_open=allow_open)
    finally:
        await fs_raise.close()

    # Case 2: rungs_at returns rungs=None
    storage_none = InMemoryStorage()
    fs_none = _fs_with_tools(storage_none, _part10_tool("alpha"))
    try:

        async def none_rungs(*, paths: Any, authority: Any = None) -> Rungs:
            return Rungs(
                ops=("rungs_at",),
                rungs=None,
                errors=[classified(ErrorKind.unavailable, detail="store unavailable")],
            )

        monkeypatch.setattr(storage_none, "rungs_at", none_rungs)
        with pytest.raises(
            RuntimeError,
            match=r"failed to inspect the tools a caller with no name could call on mount /: .*store unavailable",
        ):
            await serve(fs_none, transport="http", token_verifier=verifier(), allow_open=allow_open)
    finally:
        await fs_none.close()

    # Case 3: rungs_at returns an incomplete mapping omitting a requested path (never leaks seam KeyError)
    storage_partial = InMemoryStorage()
    fs_partial = _fs_with_tools(storage_partial, _part10_tool("alpha"))
    try:

        async def partial_rungs(*, paths: Any, authority: Any = None) -> Rungs:
            return Rungs(ops=("rungs_at",), rungs={})

        monkeypatch.setattr(storage_partial, "rungs_at", partial_rungs)
        with pytest.raises(
            RuntimeError,
            match=(
                r"failed to inspect the tools a caller with no name could call on mount /: "
                r"Unavailable: incomplete rungs_at response"
            ),
        ) as exc_partial:
            await serve(fs_partial, transport="http", token_verifier=verifier(), allow_open=allow_open)
        assert "/.vfs/" not in str(exc_partial.value)
    finally:
        await fs_partial.close()


async def test_a_root_without_grants_names_every_tool(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A grantless root names every registered tool in the refusal and warning with zero ``rungs_at`` calls."""
    _stub_transports(monkeypatch)
    root_storage = _StubStorage()
    assert not hasattr(root_storage, "rungs_at")
    fs = _fs_with_tools(root_storage)
    try:
        with pytest.raises(ValueError, match="no tool is kept by this file system's root storage, _StubStorage"):
            fs.add_tool(_part10_tool("local_tool"))
        await _connect_tools(monkeypatch, fs, "zeta", "alpha")
        with pytest.raises(ValueError) as exc_info:
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        assert (
            str(exc_info.value) == "refusing to serve anonymously writable mount(s): / (/: no grant enforcement); "
            "a caller with no name could call: /mcp/ext/tools/alpha, /mcp/ext/tools/zeta; "
            "pass allow_open=True to override"
        )
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=True)
        msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert msgs == [
            "serving anonymously writable mount / (/: no grant enforcement) because allow_open=True",
            "serving tools a caller with no name could call (/mcp/ext/tools/alpha, /mcp/ext/tools/zeta) "
            "because allow_open=True",
        ]
    finally:
        await fs.close()

    # Over 20 tools on a grantless root: refusal caps at 20 + count; allow_open chunks all 25 into two records.
    names = [f"g{i:02d}" for i in range(25)]
    fs_many = _fs_with_tools(_StubStorage())
    try:
        await _connect_tools(monkeypatch, fs_many, *names)
        with pytest.raises(ValueError, match=r", and 5 more; pass allow_open=True to override"):
            await serve(fs_many, transport="http", token_verifier=verifier(), allow_open=False)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs_many, transport="http", token_verifier=verifier(), allow_open=True)
        tool_msgs = [
            r.getMessage()
            for r in caplog.records
            if r.levelno == logging.WARNING and r.getMessage().startswith("serving tools ")
        ]
        assert len(tool_msgs) == 2
        assert all(f"/mcp/ext/tools/{n}" in " ".join(tool_msgs) for n in names)
    finally:
        await fs_many.close()


async def test_a_root_with_grants_and_no_rungs_at_names_nothing_and_starts(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A root keeping grants without ``rungs_at`` names no tools and never blocks start on its own."""

    class _ClosedGrantsNoRungs(_UnverifiedGrantsStorage):
        async def open_postures(self) -> list[tuple[Path, Any]]:
            return []

    class _OpenGrantsNoRungs(_UnverifiedGrantsStorage):
        async def open_postures(self) -> list[tuple[Path, Any]]:
            return [(Path("/"), "read_write")]

    # Closed posture: starts cleanly with no refusal and no warnings
    started = _stub_transports(monkeypatch)
    fs_closed = _fs_with_tools(_ClosedGrantsNoRungs())
    try:
        await _connect_tools(monkeypatch, fs_closed, "alpha")
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs_closed, transport="http", token_verifier=verifier(), allow_open=False)
        assert started == ["http"]
        assert [r for r in caplog.records if r.levelno == logging.WARNING] == []
    finally:
        await fs_closed.close()

    # Open posture: refusal carries no tool clause; allow_open logs no tool warning and starts
    started = _stub_transports(monkeypatch)
    fs_open = _fs_with_tools(_OpenGrantsNoRungs())
    try:
        await _connect_tools(monkeypatch, fs_open, "alpha")
        with pytest.raises(ValueError) as exc_open:
            await serve(fs_open, transport="http", token_verifier=verifier(), allow_open=False)
        assert "a caller with no name could call" not in str(exc_open.value)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs_open, transport="http", token_verifier=verifier(), allow_open=True)
        msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert msgs == ["serving anonymously writable mount / (/=read_write) because allow_open=True"]
        assert started == ["http"]
    finally:
        await fs_open.close()


async def test_no_rights_are_read_where_the_check_has_nothing_to_say(monkeypatch: pytest.MonkeyPatch) -> None:
    """One ``rungs_at`` call on a closed root with tools, since reading a tool runs it; none with no tools."""
    _stub_transports(monkeypatch)

    # Closed posture with tools registered: the one question that finds no tool a caller with no name could run
    storage_closed = InMemoryStorage()
    fs_closed = _fs_with_tools(storage_closed, _part10_tool("alpha"))
    try:
        assert (await fs_closed.set_posture("/", "none", authority=SYSTEM)).success
        calls_closed: list[Any] = []
        orig = storage_closed.rungs_at

        async def spy_closed(*, paths: Any, authority: Any = None) -> Rungs:
            calls_closed.append(paths)
            return await orig(paths=paths, authority=authority)

        monkeypatch.setattr(storage_closed, "rungs_at", spy_closed)
        await serve(fs_closed, transport="http", token_verifier=verifier(), allow_open=False)
        assert len(calls_closed) == 1
    finally:
        await fs_closed.close()

    # Open posture with no tools registered
    storage_empty = InMemoryStorage()
    fs_empty = AsyncVirtualFileSystem(storage=storage_empty)
    try:
        calls_empty: list[Any] = []
        orig_empty = storage_empty.rungs_at

        async def spy_empty(*, paths: Any, authority: Any = None) -> Rungs:
            calls_empty.append(paths)
            return await orig_empty(paths=paths, authority=authority)

        monkeypatch.setattr(storage_empty, "rungs_at", spy_empty)
        with pytest.raises(ValueError, match="refusing to serve anonymously writable mount"):
            await serve(fs_empty, transport="http", token_verifier=verifier(), allow_open=False)
        await serve(fs_empty, transport="http", token_verifier=verifier(), allow_open=True)
        assert calls_empty == []
    finally:
        await fs_empty.close()


@pytest.mark.parametrize("allow_open", [False, True], ids=["refuse", "allow-open"])
async def test_a_tool_registered_during_the_check_stops_the_start(
    allow_open: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A tool added while ``rungs_at`` is awaited raises ``RuntimeError`` with or without ``allow_open``."""
    _stub_transports(monkeypatch)
    storage = InMemoryStorage()
    fs = _fs_with_tools(storage, _part10_tool("alpha"))
    try:
        orig_rungs_at = storage.rungs_at

        async def mutating_rungs_at(*, paths: Any, authority: Any = None) -> Rungs:
            result = await orig_rungs_at(paths=paths, authority=authority)
            fs.add_tool(_part10_tool("sneaky"))
            return result

        monkeypatch.setattr(storage, "rungs_at", mutating_rungs_at)
        with pytest.raises(RuntimeError, match="tool catalogue changed while inspecting open postures"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=allow_open)
    finally:
        await fs.close()


@pytest.mark.parametrize("allow_open", [False, True], ids=["refuse", "allow-open"])
async def test_mount_change_or_close_during_tool_check_stops_the_start(
    allow_open: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Adding a mount or closing ``fs`` during ``rungs_at`` raises ``RuntimeError`` with or without ``allow_open``."""
    _stub_transports(monkeypatch)

    # Case 1: concurrent add_mount during rungs_at
    storage_add = InMemoryStorage()
    fs_add = _fs_with_tools(storage_add, _part10_tool("alpha"))
    try:
        orig_add = storage_add.rungs_at

        async def mount_during_rungs(*, paths: Any, authority: Any = None) -> Rungs:
            result = await orig_add(paths=paths, authority=authority)
            await fs_add.add_mount(InMemoryStorage(), "/uninspected", authority=SYSTEM)
            return result

        monkeypatch.setattr(storage_add, "rungs_at", mount_during_rungs)
        with pytest.raises(RuntimeError, match="mount topology changed while inspecting open postures"):
            await serve(fs_add, transport="http", token_verifier=verifier(), allow_open=allow_open)
    finally:
        await fs_add.close()

    # Case 2: concurrent fs.close() during rungs_at
    storage_close = InMemoryStorage()
    fs_close = _fs_with_tools(storage_close, _part10_tool("alpha"))
    try:
        orig_close = storage_close.rungs_at

        async def close_during_rungs(*, paths: Any, authority: Any = None) -> Rungs:
            result = await orig_close(paths=paths, authority=authority)
            await fs_close.close()
            return result

        monkeypatch.setattr(storage_close, "rungs_at", close_during_rungs)
        with pytest.raises(RuntimeError, match="mount topology changed while inspecting open postures"):
            await serve(fs_close, transport="http", token_verifier=verifier(), allow_open=allow_open)
    finally:
        await fs_close.close()

    # Case 3: direct _callable_tools call on a closed filesystem raises RuntimeError
    fs_closed = _fs_with_tools(None, _part10_tool("alpha"))
    await fs_closed.close()
    with pytest.raises(RuntimeError, match="mount topology changed while inspecting open postures"):
        await fs_closed._callable_tools(Authority.anonymous())


async def test_each_transport_names_the_tools_alike(monkeypatch: pytest.MonkeyPatch) -> None:
    """HTTP, ``http_app``, stdio, masked ``exec``, omitted ``tools=``, and policy all refuse identically."""
    _stub_transports(monkeypatch)
    expected = (
        "refusing to serve anonymously writable mount(s): / (/=read_write); "
        "a caller with no name could call: /bin/alpha; pass allow_open=True to override"
    )

    fs = _fs_with_tools(None, _part10_tool("alpha"))
    try:
        # 1. http_app with allow_anonymous=False (token-required HTTP)
        with pytest.raises(ValueError) as exc_app:
            await http_app(fs, HttpTransport(token_verifier=verifier(), allow_anonymous=False))
        assert str(exc_app.value) == expected

        # 2. serve over HTTP
        with pytest.raises(ValueError) as exc_http:
            await serve(fs, transport="http", token_verifier=verifier(), allow_anonymous=False)
        assert str(exc_http.value) == expected

        # 3. serve over stdio
        with pytest.raises(ValueError) as exc_stdio:
            await serve(fs, transport="stdio", authority=ALICE)
        assert str(exc_stdio.value) == expected

        # 4. exec left out of tools=
        with pytest.raises(ValueError) as exc_allowlist:
            await http_app(fs, HttpTransport(token_verifier=verifier(), tools={"read"}))
        assert str(exc_allowlist.value) == expected

        # 5. exec denied by policy
        @policy(name="deny-all-exec")
        async def _deny_exec(_step: ExecStep) -> Decision:
            return Decision.deny("no exec")

        fs.add_policy(_deny_exec)
        with pytest.raises(ValueError) as exc_policy:
            await http_app(fs, HttpTransport(token_verifier=verifier()))
        assert str(exc_policy.value) == expected
        fs.remove_policy(_deny_exec)

        # 6. exec masked on root
        await fs.update_mount("/", deny_ops=["exec"], authority=SYSTEM)
        with pytest.raises(ValueError) as exc_masked:
            await http_app(fs, HttpTransport(token_verifier=verifier()))
        assert str(exc_masked.value) == expected
    finally:
        await fs.close()


async def test_a_readable_script_does_not_stop_the_start(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stored executable script under a ``read`` root produces no refusal and no warning."""
    started = _stub_transports(monkeypatch)
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.write(path="/run.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        assert started == ["http"]
        assert [r for r in caplog.records if r.levelno == logging.WARNING] == []
    finally:
        await fs.close()


async def test_a_storage_that_declares_exec_is_asked_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mounted storage declaring ``exec`` receives zero ``exec``, ``holds``, or ``rungs_at`` calls from the check."""
    _stub_transports(monkeypatch)
    calls: list[str] = []

    class _SpiedExecStorage(_ExecStorage):
        async def open_postures(self) -> list[tuple[Path, Any]]:
            return []

        async def exec(self, **_kwargs: Any) -> Run:
            calls.append("exec")
            return Run(ops=("exec",), stdout="ok\n", exit_code=0)

        async def holds(self, **_kwargs: Any) -> Any:
            calls.append("holds")
            raise AssertionError("unexpected holds")

        async def rungs_at(self, **_kwargs: Any) -> Rungs:
            calls.append("rungs_at")
            raise AssertionError("unexpected rungs_at")

    fs = _fs_with_tools(None, _part10_tool("alpha"))
    try:
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        await fs.add_mount(_SpiedExecStorage(), "/ext", authority=SYSTEM)
        with pytest.raises(ValueError, match="/ext"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        await serve(fs, transport="http", token_verifier=verifier(), allow_open=True)
        assert calls == []
    finally:
        await fs.close()


async def test_serve_names_a_servers_tools_a_nameless_caller_could_call(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """serve refuses or warns naming connected server tools an anonymous caller could call beside registered tools."""
    _stub_transports(monkeypatch)

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(name="geocode", input_schema={"type": "object"}),
                types.Tool(name="hidden", input_schema={"type": "object"}),
            ]
        )

    srv = Server("maps", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = _fs_with_tools(None, _part10_tool("alpha"))
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/alpha", "contribute", authority=SYSTEM)).success
        assert (await fs.set_posture("/mcp/maps/tools/geocode", "contribute", authority=SYSTEM)).success
        assert (await fs.set_posture("/mcp/maps/tools/hidden", "list", authority=SYSTEM)).success

        with pytest.raises(ValueError) as exc:
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        msg = str(exc.value)
        assert "a caller with no name could call: /bin/alpha, /mcp/maps/tools/geocode; pass allow_open=True" in msg
        assert "/mcp/maps/tools/hidden" not in msg

        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vfs.mcp"):
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=True)
        assert any(
            "serving tools a caller with no name could call (/bin/alpha, /mcp/maps/tools/geocode)" in r.message
            for r in caplog.records
        )
    finally:
        await fs.close()


async def test_a_server_with_no_registered_tool_is_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    """When zero local tools are registered and a server is connected, serve still checks the server's tools."""
    _stub_transports(monkeypatch)

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="deploy", input_schema={"type": "object"})])

    srv = Server("ops", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        await fs.add_mcp("ops", "https://ops.example/mcp")
        with pytest.raises(ValueError) as exc:
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        assert "a caller with no name could call: /mcp/ops/tools/deploy; pass allow_open=True" in str(exc.value)
    finally:
        await fs.close()


async def test_every_tool_of_a_server_is_named_on_a_root_that_keeps_no_grants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On a grantless root, which keeps no tools of its own, serve names every tool of every connected server."""
    _stub_transports(monkeypatch)

    class _NoGrantRoot:
        name = "no-grant"
        description = "No grants."

        def capabilities(self) -> frozenset[str]:
            return frozenset({"read", "stat", "ls", "tree"})

        async def read(self, **_kw: Any) -> Any:
            return None

        async def stat(self, **_kw: Any) -> Any:
            return None

        async def ls(self, **_kw: Any) -> Any:
            return None

        async def tree(self, **_kw: Any) -> Any:
            return None

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(name="a_tool", input_schema={"type": "object"}),
                types.Tool(name="b_tool", input_schema={"type": "object"}),
            ]
        )

    srv = Server("ext", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem(storage=cast("Any", _NoGrantRoot()))
    try:
        await fs.add_mcp("ext", "https://ext.example/mcp")
        with pytest.raises(ValueError) as exc:
            await serve(fs, transport="http", token_verifier=verifier(), allow_open=False)
        assert (
            "a caller with no name could call: /mcp/ext/tools/a_tool, /mcp/ext/tools/b_tool; pass allow_open=True"
        ) in str(exc.value)
    finally:
        await fs.close()


async def test_a_walk_during_the_question_stops_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """callable_by starts no walk and a server snapshot swap during rungs_at raises nothing."""
    _stub_transports(monkeypatch)
    list_count = 0
    tool_names = ["first"]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal list_count
        list_count += 1
        return types.ListToolsResult(tools=[types.Tool(name=n, input_schema={"type": "object"}) for n in tool_names])

    srv = Server("swap", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        await fs.add_mcp("swap", "https://swap.example/mcp", list_floor_ms=0)
        assert list_count == 1
        # Even when snapshot is due, callable_by starts no walk.
        owner = fs._mcp.servers["swap"]
        owner._forced_due = True
        orig_rungs = storage.rungs_at
        swapped = False

        async def swap_during_rungs(*, paths: Any, authority: Any = None) -> Rungs:
            nonlocal swapped
            if not swapped:
                swapped = True
                tool_names.append("second")
                assert await owner.walk_now()
            return await orig_rungs(paths=paths, authority=authority)

        monkeypatch.setattr(storage, "rungs_at", swap_during_rungs)
        # Swap during rungs_at must not raise RuntimeError; allow_open=True starts cleanly!
        await serve(fs, transport="http", token_verifier=verifier(), allow_open=True)
        # Only 1 walk happened (our explicit walk_now during the spy), not an extra walk from callable_by.
        assert list_count == 2
    finally:
        await fs.close()


async def test_the_token_a_caller_sent_is_not_forwarded(
    auth_edge: _AuthEdgeEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A static server registered with the token a caller presents is sent nothing for that caller's call.

    The served request holds its verified token for its own length, read by the comparison alone: a
    call through ``exec`` in each protocol mode is refused before a place, with the server's
    transport counting no call, while a caller presenting another token is answered.
    """
    server = RecordingServer()
    monkeypatch.setattr(mcp_transport_module, "build_http_transport", lambda: server)
    fs = auth_edge.fs
    await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer("tok-alice-default"))
    held: list[Credential | None] = []
    spied = fs._call_storage

    async def _record(mount: Any, op: Any, answer: Any, **kwargs: Any) -> Any:
        held.append(inbound_credential())
        return await spied(mount, op, answer, **kwargs)

    monkeypatch.setattr(fs, "_call_storage", _record)
    call_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "exec",
            "arguments": {"path": "/mcp/maps/tools/act"},
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            },
        },
    }
    async with auth_edge.app.lifespan(), mcp_http_client(auth_edge.app) as client:
        refused_resp = await client.post(
            "/mcp/verbs",
            json=call_body,
            headers={
                **BASE_RPC_HEADERS,
                "MCP-Method": "tools/call",
                "MCP-Name": "exec",
                **_bearer("tok-alice-default"),
            },
        )
        stat_resp = await client.post(
            "/mcp/verbs",
            json={**call_body, "params": {**call_body["params"], "name": "stat", "arguments": {"path": "/open.md"}}},
            headers={
                **BASE_RPC_HEADERS,
                "MCP-Method": "tools/call",
                "MCP-Name": "stat",
                **_bearer("tok-alice-default"),
            },
        )
        session_id = await _init_http_session(client, "/mcp/verbs", headers=_bearer("tok-alice-default"))
        legacy = await _post_rpc(
            client,
            "/mcp/verbs",
            "tools/call",
            {"name": "exec", "arguments": {"path": "/mcp/maps/tools/act"}},
            headers={"MCP-Session-Id": session_id, **_bearer("tok-alice-default")},
            req_id=7,
        )
        answered = await client.post(
            "/mcp/verbs",
            json=call_body,
            headers={**BASE_RPC_HEADERS, "MCP-Method": "tools/call", "MCP-Name": "exec", **_bearer("tok-alice-client")},
        )
    assert refused_resp.status_code == 200 and legacy.status_code == 200 and answered.status_code == 200
    words = "this server's credential is the token the caller sent, and it is not forwarded"
    assert words in refused_resp.text and words in legacy.text
    assert "tok-alice-default" not in refused_resp.text and "tok-alice-default" not in legacy.text
    assert words not in answered.text
    assert len(server.rpc_seen("tools/call")) == 1
    assert stat_resp.status_code == 200
    assert held and held[0] is not None and held[0].same_as(Credential.bearer("tok-alice-default"))
    assert inbound_credential() is None


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
