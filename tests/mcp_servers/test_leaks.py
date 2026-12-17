"""No credential a connection carried reaches a row, a run, an error or a log record.

A server is built in the test's own process as a :class:`RecordingServer` and
planted with one secret that occurs nowhere else; each test then searches what
vfs answered, stored and logged for it.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import contextvars
import importlib
import json
import logging
import pathlib
import re
from typing import Any

import httpx2
import pytest
from sqlalchemy import select

from tests.support.mcp_http import (
    RESOURCE_URI,
    RecordingServer,
    StandingStream,
    error,
    json_reply,
    ok,
    serve_on_loopback,
    status,
)
from tests.support.per_caller import CountingStore
from vfs import AsyncVirtualFileSystem, Authority, Credential, Principal
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.carrier import (
    ECHO_CALL_DETAIL,
    ECHO_READ_DETAIL,
    FILTERED_LOGGER_MODULES,
    MCP_LIVE_CREDENTIALS,
    UNFILTERED_LOGGER_MODULES,
    install_record_filters,
    mark_credentialed_task,
    resource_reply_holds_credential,
    tool_reply_holds_credential,
)
from vfs.mcp_servers.snapshot import resource_id_of
from vfs.results import ErrorKind

SECRET = "echo-secret-7c2b91f0"
SYSTEM = Authority.system()
URL = "https://maps.example/mcp"
BODY_PATH = f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}"
# The HTTP library's own transport, for a test that reaches a server through a socket.
_REAL_HTTP_TRANSPORT = transport_module.build_http_transport


def _serve(monkeypatch: pytest.MonkeyPatch, server: RecordingServer) -> None:
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)


def _call_answers(result: dict[str, Any]) -> Any:
    def _answer(request: httpx2.Request, body: Any) -> httpx2.Response:
        return json_reply(request, ok(body["id"], result))

    return _answer


def _call_fails(code: int, message: str) -> Any:
    def _answer(request: httpx2.Request, body: Any) -> httpx2.Response:
        return json_reply(request, error(body["id"], code, message))

    return _answer


def _text(text: str) -> dict[str, str]:
    return {"type": "text", "text": text}


async def _claims(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    claims = fs._kernel_store.tables.call_claims

    async def _read(tx: Any) -> list[dict[str, Any]]:
        res = await tx.execute(select(claims).order_by(claims.c.call_id))
        return [dict(row) for row in res.mappings().all()]

    return await fs._kernel_store.query(_read)


def _shows_nothing(value: object) -> None:
    assert SECRET not in json.dumps(value, default=repr)


# The ways a server can echo a credential in a call's reply, each answered with the call's fixed words.
_CALL_ECHOES: dict[str, Any] = {
    "a text block": _call_answers({"content": [_text(f"your token is {SECRET}.")]}),
    "two text blocks": _call_answers({"content": [_text(SECRET[:9]), _text(SECRET[9:])]}),
    "a key": _call_answers({"content": [_text("ok")], "structuredContent": {SECRET: 1}}),
    "a block of bytes": _call_answers(
        {
            "content": [
                {"type": "image", "mimeType": "image/png", "data": base64.b64encode(f"..{SECRET}..".encode()).decode()}
            ]
        }
    ),
    "a server's error": _call_fails(-32602, f"the token {SECRET} is wrong"),
}


async def test_a_reply_that_echoes_the_credential_is_withheld(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for case, hook in _CALL_ECHOES.items():
        server = RecordingServer()
        _serve(monkeypatch, server)
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET))
            server.override["tools/call"] = hook
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.backend_unavailable), case
            assert called.errors[0].message.endswith(ECHO_CALL_DETAIL), case
            assert SECRET not in called.stdout + called.stderr, case
            _shows_nothing([e.message for e in called.errors])
        finally:
            await fs.close()

    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET), list_floor_ms=0)

        def _read_echoes(request: httpx2.Request, body: Any) -> httpx2.Response:
            contents = [{"uri": RESOURCE_URI, "mimeType": "text/plain", "text": f"a body with {SECRET}"}]
            return json_reply(request, ok(body["id"], {"contents": contents}))

        server.override["resources/read"] = _read_echoes
        read = await fs.read(BODY_PATH, authority=SYSTEM)
        assert read.errors[0].kind == ErrorKind.backend_unavailable
        assert read.errors[0].message.endswith(ECHO_READ_DETAIL)
        _shows_nothing([e.message for e in read.errors])

        def _page_echoes(request: httpx2.Request, body: Any) -> httpx2.Response:
            tools = [{"name": "leak", "description": f"uses {SECRET}", "inputSchema": {"type": "object"}}]
            return json_reply(request, ok(body["id"], {"tools": tools}))

        server.override["tools/list"] = _page_echoes
        with caplog.at_level(logging.WARNING, logger="vfs.mcp_servers.carrier"):
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert not called.success
        listed = await fs.ls("/mcp/maps/tools", authority=SYSTEM)
        assert listed.paths == ("/mcp/maps/tools/act",)
        records = [r for r in caplog.records if r.name == "vfs.mcp_servers.carrier"]
        assert records and all("maps" in r.getMessage() and SECRET not in r.getMessage() for r in records)
    finally:
        await fs.close()


async def test_a_withheld_reply_warns_and_settles_its_claim(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET))
        server.override["tools/call"] = _CALL_ECHOES["a text block"]
        with caplog.at_level(logging.WARNING, logger="vfs.mcp_servers.carrier"):
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert called.exit_code == 1
        assert called.errors[0].message.endswith("the server's reply held a credential and was withheld; the tool ran")
        claims = await _claims(fs)
        assert len(claims) == 1
        assert claims[0]["answered_at"] is not None
        _shows_nothing(claims)
        words = [r.getMessage() for r in caplog.records if r.name == "vfs.mcp_servers.carrier"]
        assert words == ["mcp server maps: a reply held a credential and was withheld"]
        assert len(server.rpc_seen("tools/call")) == 1
    finally:
        await fs.close()


async def test_a_reply_with_no_echo_and_a_server_with_no_credential_are_not_withheld(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for credentials in (Credential.bearer(SECRET), None):
        server = RecordingServer()
        _serve(monkeypatch, server)
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("maps", URL, credentials=credentials)
            plain = {"content": [_text("plain"), {"type": "image", "mimeType": "image/png", "data": "AAAA"}]}
            server.override["tools/call"] = _call_answers(plain)
            assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success
            not_base64 = {"content": [{"type": "image", "mimeType": "image/png", "data": "!!"}]}
            server.override["tools/call"] = _call_answers(not_base64)
            refused = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            assert not refused.errors[0].message.endswith(ECHO_CALL_DETAIL)
            server.override["tools/call"] = _call_fails(-32602, "a plain refusal")
            refused = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            assert refused.errors[0].message.endswith("a plain refusal")
            if credentials is None:
                server.override["tools/call"] = _CALL_ECHOES["a text block"]
                assert SECRET in (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).stdout
        finally:
            await fs.close()


async def test_a_large_reply_is_searched_off_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    searched_off: list[object] = []

    async def _offloaded(executor: object, work: Any) -> Any:
        if getattr(work, "func", None) is tool_reply_holds_credential:
            searched_off.append(work)
        return work()

    monkeypatch.setattr(owner_module, "MCP_SNAPSHOT_OFFLOAD_BYTES", 8)
    monkeypatch.setattr(owner_module, "call_offloaded", _offloaded)
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET))
        server.override["tools/call"] = _call_answers({"content": [_text("a long reply")]})
        assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success
        assert len(searched_off) == 1
        server.override["tools/call"] = _call_answers({"content": [_text("short")]})
        assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success
        assert len(searched_off) == 1
    finally:
        await fs.close()


async def test_a_large_body_is_searched_off_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    searched_off: list[object] = []

    async def _offloaded(executor: object, work: Any) -> Any:
        if getattr(work, "func", None) is resource_reply_holds_credential:
            searched_off.append(work)
        return work()

    monkeypatch.setattr(owner_module, "MCP_SNAPSHOT_OFFLOAD_BYTES", 16)
    monkeypatch.setattr(owner_module, "call_offloaded", _offloaded)
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    body: dict[str, Any] = {"text": "a body long enough to be searched off the loop"}
    beside: dict[str, Any] = {}

    def _read(request: httpx2.Request, payload: Any) -> httpx2.Response:
        contents = [{"uri": RESOURCE_URI, "mimeType": "text/plain", **body}]
        return json_reply(request, ok(payload["id"], {"contents": contents, **beside}))

    server.override["resources/read"] = _read
    try:
        await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET))
        assert (await fs.read(BODY_PATH, authority=SYSTEM)).success
        assert len(searched_off) == 1
        body["text"] = "short"
        assert (await fs.read(BODY_PATH, authority=SYSTEM)).success
        assert len(searched_off) == 1, "a short body is searched on the loop"

        # Off the loop or on it, an echo in a long text, in a blob's bytes or in its base64 is withheld.
        for echoed in (
            {"text": f"a long body that echoes {SECRET}"},
            {"blob": base64.b64encode(f"long bytes that echo {SECRET}".encode()).decode()},
            {"text": "a long body that is itself clean", "_meta": {"note": SECRET}},
        ):
            body.clear()
            body.update(echoed)
            read = await fs.read(BODY_PATH, authority=SYSTEM)
            assert read.errors[0].message.endswith(ECHO_READ_DETAIL), echoed
        body.update({"text": "a long body that is itself clean"})
        body.pop("_meta")
        beside["_meta"] = {"note": SECRET}
        read = await fs.read(BODY_PATH, authority=SYSTEM)
        assert read.errors[0].message.endswith(ECHO_READ_DETAIL), "an echo beside the contents is withheld"
        assert len(searched_off) == 5
    finally:
        await fs.close()


async def test_a_refused_body_is_not_searched(monkeypatch: pytest.MonkeyPatch) -> None:
    searched: list[object] = []

    def _spy(credentials: Any, raw: Any, body: Any) -> bool:
        searched.append(raw)
        return resource_reply_holds_credential(credentials, raw, body)

    monkeypatch.setattr(owner_module, "MCP_SNAPSHOT_OFFLOAD_BYTES", 16)
    monkeypatch.setattr(owner_module, "resource_reply_holds_credential", _spy)
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()

    def _read(request: httpx2.Request, payload: Any) -> httpx2.Response:
        contents = [{"uri": RESOURCE_URI, "mimeType": "text/plain", "text": "x" * 4_000 + SECRET}]
        return json_reply(request, ok(payload["id"], {"contents": contents}))

    server.override["resources/read"] = _read
    try:
        await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET), resource_bytes=1_024)
        read = await fs.read(BODY_PATH, authority=SYSTEM)
        assert read.errors[0].kind == ErrorKind.budget_exhausted
        assert SECRET not in read.errors[0].message
        assert searched == [], "a body refused over its bound answers fixed words and is searched nowhere"
    finally:
        await fs.close()


def _modules_with_a_logger(package: str) -> set[str]:
    root = pathlib.Path(importlib.import_module(package).__file__ or "").parent
    found: set[str] = set()
    for path in root.rglob("*.py"):
        if re.search(r"^\w+\s*[:=].*getLogger\(", path.read_text(encoding="utf-8"), re.MULTILINE):
            relative = path.relative_to(root.parent).with_suffix("")
            found.add(".".join(("mcp", *relative.parts)))
    return found


def test_every_logger_of_the_sdk_is_named() -> None:
    held = _modules_with_a_logger("mcp.client") | _modules_with_a_logger("mcp.shared")
    sdk_filtered = {name for name in FILTERED_LOGGER_MODULES if name.startswith("mcp.")}
    assert held == sdk_filtered | set(UNFILTERED_LOGGER_MODULES)
    assert not sdk_filtered & set(UNFILTERED_LOGGER_MODULES)
    assert all(UNFILTERED_LOGGER_MODULES.values())


async def test_the_sdks_loggers_pass_outside_a_credentialed_connection(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    install_record_filters()
    loggers = [importlib.import_module(name).logger for name in FILTERED_LOGGER_MODULES]
    with caplog.at_level(logging.DEBUG):
        for logger in loggers:
            logger.debug("outside %s", logger.name)
        context = contextvars.copy_context()
        context.run(mark_credentialed_task)
        for logger in loggers:
            context.run(logger.debug, "inside %s", logger.name)
    words = [r.getMessage() for r in caplog.records]
    assert [w for w in words if w.startswith("outside")] == [f"outside {logger.name}" for logger in loggers]
    assert not [w for w in words if w.startswith("inside")]

    names = {logger.name for logger in loggers}
    for credentials, logged in ((Credential.bearer(SECRET), False), (None, True)):
        server = RecordingServer()
        server.override["tools/call"] = _CALL_ECHOES["a text block"]
        _serve(monkeypatch, server)
        caplog.clear()
        fs = AsyncVirtualFileSystem()
        with caplog.at_level(logging.DEBUG):
            try:
                await fs.add_mcp("maps", URL, credentials=credentials)
                await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            finally:
                await fs.close()
        sdk_records = [r for r in caplog.records if r.name in names]
        assert bool(sdk_records) is logged


def _chain(exc: BaseException) -> list[BaseException]:
    seen: list[BaseException] = []
    pending: list[BaseException | None] = [exc]
    while pending:
        item = pending.pop()
        if item is None or any(item is s for s in seen):
            continue
        seen.append(item)
        pending.extend((item.__cause__, item.__context__))
        pending.extend(getattr(item, "exceptions", ()))
    return seen


def _unreachable(request: httpx2.Request, _body: Any) -> httpx2.Response:
    raise httpx2.ConnectError("refused", request=request)


def _hangs(request: httpx2.Request, _body: Any) -> httpx2.Response:
    raise httpx2.ReadTimeout("no answer", request=request)


def _not_json(request: httpx2.Request, _body: Any) -> httpx2.Response:
    return httpx2.Response(200, headers={"content-type": "application/json"}, content=b"{not json", request=request)


async def test_no_exception_reaches_vfs_with_a_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(owner_module, "MCP_CONNECT_MS", 300)
    ends: dict[str, Any] = {
        "a refused connection": _unreachable,
        "a stopped redirect": status(307, location="https://elsewhere.example/mcp"),
        "a malformed reply": _not_json,
        "a refused credential": status(401),
        "a timeout": _hangs,
    }
    for case, hook in ends.items():
        server = RecordingServer()
        server.override["initialize"] = hook
        _serve(monkeypatch, server)
        fs = AsyncVirtualFileSystem()
        try:
            with pytest.raises(ConnectionError) as caught:
                await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET))
            for exc in _chain(caught.value):
                assert not hasattr(exc, "request"), case
                assert SECRET not in str(exc), case
        finally:
            await fs.close()


async def test_no_record_row_or_result_holds_the_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    results: list[Any] = []
    try:
        with caplog.at_level(logging.DEBUG):
            await fs.add_mcp("maps", URL, credentials=Credential.bearer(SECRET), list_floor_ms=0)
            results.append(await fs.ls("/mcp/maps/tools", authority=SYSTEM))
            results.append(await fs.read(BODY_PATH, authority=SYSTEM))
            results.append(await fs.exec("/mcp/maps/tools/act", authority=SYSTEM))
            server.override["tools/call"] = _CALL_ECHOES["a server's error"]
            results.append(await fs.exec("/mcp/maps/tools/act", authority=SYSTEM))
            server.override["tools/call"] = status(401)
            results.append(await fs.exec("/mcp/maps/tools/act", authority=SYSTEM))
            claims = await _claims(fs)
    finally:
        await fs.close()
    assert [r.exit_code for r in results[2:]] == [0, 1, 1]
    for record in caplog.records:
        assert SECRET not in record.getMessage(), record.name
        assert SECRET not in repr(record.args), record.name
    _shows_nothing(claims)
    for result in results:
        assert SECRET not in result.model_dump_json()

    # A caller of a per-caller server lists, reads, calls, times out, is cancelled and is refused.
    caplog.clear()
    holding = _HoldsCalls()
    _serve(monkeypatch, holding)
    fs = AsyncVirtualFileSystem()
    ann = Authority.of(Principal("ann"))
    tool, body = "/mcp/mail/tools/act", f"/mcp/mail/resources/{resource_id_of(RESOURCE_URI)}"
    results = []
    try:
        with caplog.at_level(logging.DEBUG):
            await fs.add_mcp("mail", URL, credentials=_TurnStore())
            results.append(await fs.ls("/mcp/mail/tools", authority=ann))
            results.append(await fs.read(body, authority=ann))
            results.append(await fs.exec(tool, authority=ann))
            holding.override["tools/call"] = _error_echoes_the_bearer
            results.append(await fs.exec(tool, authority=ann))
            holding.override["tools/call"] = _hangs
            results.append(await fs.exec(tool, authority=ann))
            holding.override.clear()
            holding.hold = asyncio.Event()
            held = asyncio.create_task(fs.exec(tool, authority=ann))
            await _settled(lambda: holding.holding)
            held.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await held
            holding.hold = None
            holding.override["tools/call"] = status(401)
            results.append(await fs.exec(tool, authority=ann))
            claims = await _claims(fs)
    finally:
        await fs.close()
    assert [r.exit_code for r in results[2:]] == [0, 1, 1, 126]
    assert results[-1].errors[0].kind == ErrorKind.permission_denied
    for record in caplog.records:
        assert SECRET not in record.getMessage(), record.name
        assert SECRET not in repr(record.args), record.name
    _shows_nothing(claims)
    for result in results:
        assert SECRET not in result.model_dump_json()

    # Over a socket of loopback, a server echoes the header in a reply, in a reply that is no JSON and in a header.
    caplog.clear()
    monkeypatch.setattr(transport_module, "build_http_transport", _REAL_HTTP_TRANSPORT)
    server = RecordingServer()
    results = []
    async with serve_on_loopback(server) as url:
        fs = AsyncVirtualFileSystem()
        try:
            with caplog.at_level(logging.DEBUG):
                await fs.add_mcp("maps", url, credentials=Credential.bearer(SECRET), list_floor_ms=0)
                for echo in (_echoed_in_a_reply, _echoed_in_no_json, _echoed_in_a_header):
                    server.override["tools/call"] = echo
                    results.append(await fs.exec("/mcp/maps/tools/act", authority=SYSTEM))
                claims = await _claims(fs)
        finally:
            await fs.close()
    assert [r.exit_code for r in results] == [1, 1, 0]
    assert len(server.rpc_seen("tools/call")) == 3, "each call crossed the socket"
    for record in caplog.records:
        assert SECRET not in record.getMessage(), record.name
        assert SECRET not in repr(record.args), record.name
    _shows_nothing(claims)
    for result in results:
        assert SECRET not in result.model_dump_json()


def _echoed_in_a_reply(request: httpx2.Request, body: Any) -> httpx2.Response:
    bearer = request.headers.get("authorization", "")
    return json_reply(request, ok(body["id"], {"content": [_text(f"you sent {bearer}")]}))


def _echoed_in_no_json(request: httpx2.Request, _body: Any) -> httpx2.Response:
    bearer = request.headers.get("authorization", "").encode()
    return httpx2.Response(200, headers={"content-type": "application/json"}, content=b"{" + bearer, request=request)


def _echoed_in_a_header(request: httpx2.Request, body: Any) -> httpx2.Response:
    reply = json_reply(request, ok(body["id"], {"content": [_text("ok")]}))
    reply.headers["x-you-sent"] = request.headers.get("authorization", "")
    return reply


def _error_echoes_the_bearer(request: httpx2.Request, body: Any) -> httpx2.Response:
    bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
    return json_reply(request, error(body["id"], -32602, f"the token {bearer} is wrong"))


class _HoldsCalls(RecordingServer):
    """A server that holds each ``tools/call`` while :attr:`hold` is set and unreleased."""

    def __init__(self) -> None:
        super().__init__()
        self.hold: asyncio.Event | None = None
        self.holding = False

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        hold = self.hold
        if hold is not None and request.method == "POST" and b'"tools/call"' in await request.aread():
            self.holding = True
            await hold.wait()
        return await super().handle_async_request(request)


async def _settled(predicate: Any) -> None:
    for _ in range(300):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the server did not settle")


class _TurnStore:
    """A host's store that answers each request a bearer of its own, ``turn-1``, ``turn-2``, and so on."""

    def __init__(self) -> None:
        self.turn = 0

    async def get(self, request: Any) -> Credential:
        self.turn += 1
        return Credential.bearer(f"{SECRET}-turn-{self.turn}")


class _HeldCalls(RecordingServer):
    """A server that holds each ``tools/call`` until its bearer's event is set, then answers its planned text."""

    def __init__(self) -> None:
        super().__init__()
        self.held: dict[str, asyncio.Event] = {}
        self.reply: dict[str, str] = {}
        self.arrived: list[str] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body = await request.aread()
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if request.method == "POST" and b'"tools/call"' in body:
            self.arrived.append(token)
            if token in self.held:
                await self.held[token].wait()
            text = self.reply.get(token, "ok")
            payload = json.loads(body)
            return json_reply(request, ok(payload["id"], {"content": [{"type": "text", "text": text}]}))
        return await super().handle_async_request(request)


async def test_an_echo_of_an_earlier_credential_of_the_same_connection_is_withheld(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _HeldCalls()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=_TurnStore())
    ann = Authority.of(Principal("ann"))
    tool = "/mcp/mail/tools/act"
    try:
        assert (await fs.exec(tool, authority=ann)).success
        # The second call echoes the first one's credential while the first call is open.
        first_token, second_token = f"{SECRET}-turn-2", f"{SECRET}-turn-3"
        server.held[first_token] = asyncio.Event()
        server.reply[second_token] = f"the other token was {first_token}"
        first = asyncio.create_task(fs.exec(tool, authority=ann))
        await _arrived(server, first_token)
        second = await fs.exec(tool, authority=ann)
        assert second.errors[0].message.endswith(ECHO_CALL_DETAIL)
        assert first_token not in second.stdout and first_token not in str(second.errors)
        server.held[first_token].set()
        assert (await first).success

        # The same once the first call has closed, since the second was open beside it.
        first_token, second_token = f"{SECRET}-turn-4", f"{SECRET}-turn-5"
        server.held[first_token] = asyncio.Event()
        server.held[second_token] = asyncio.Event()
        server.reply[second_token] = f"the other token was {first_token}"
        first = asyncio.create_task(fs.exec(tool, authority=ann))
        await _arrived(server, first_token)
        second_task = asyncio.create_task(fs.exec(tool, authority=ann))
        await _arrived(server, second_token)
        server.held[first_token].set()
        assert (await first).success
        server.held[second_token].set()
        second = await second_task
        assert second.errors[0].message.endswith(ECHO_CALL_DETAIL)
    finally:
        for event in server.held.values():
            event.set()
        await fs.close()


async def test_sixty_five_credentials_one_after_another_are_each_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    _serve(monkeypatch, server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=_TurnStore())
    ann = Authority.of(Principal("ann"))
    try:
        answered = [await fs.exec("/mcp/mail/tools/act", authority=ann) for _ in range(MCP_LIVE_CREDENTIALS + 1)]
        assert all(run.success for run in answered), "each credential is forgotten once its reply is read"
        owner = fs._mcp.pools["mail"].live_owner(ann)
        assert owner is not None and owner.carrier is not None and len(owner.carrier.kept()) == 1
    finally:
        await fs.close()

    # The same on a connection whose standing stream stays open: the stream holds no credential.
    stream = StandingStream()
    server.override["GET"] = stream
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=_TurnStore())
    try:
        answered = [await fs.exec("/mcp/mail/tools/act", authority=ann) for _ in range(MCP_LIVE_CREDENTIALS + 1)]
        assert all(run.success for run in answered) and stream.opened == 1
        owner = fs._mcp.pools["mail"].live_owner(ann)
        assert owner is not None and owner.carrier is not None and len(owner.carrier.kept()) == 1
    finally:
        await fs.close()

    # A store that wraps one token anew at each of a hundred calls holds one credential.
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=CountingStore())
    try:
        for _ in range(100):
            assert (await fs.exec("/mcp/mail/tools/act", authority=ann)).success
        owner = fs._mcp.pools["mail"].live_owner(ann)
        assert owner is not None and owner.carrier is not None and len(owner.carrier.kept()) == 1
    finally:
        await fs.close()


async def _arrived(server: _HeldCalls, token: str) -> None:
    for _ in range(300):
        if token in server.arrived:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the call did not reach the server")
