"""The carrier: one header, to the exact origin registered, never across a redirect, a proxy or a refusal."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import httpx2
from mcp.shared._httpx_utils import create_mcp_http_client

from tests.mcp_servers.test_call import _claims
from tests.support.mcp_http import RESOURCE_URI, RecordingServer, SeenRequest, json_reply, ok, status
from tests.support.per_caller import CountingStore, bearers
from vfs import AsyncVirtualFileSystem, Authority, Credential, CredentialRequest, Principal
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.carrier import ACTIVE_CREDENTIAL, ECHO_CALL_DETAIL, Carrier, CarrierStoppedError
from vfs.mcp_servers.snapshot import resource_id_of
from vfs.results import ErrorKind

if TYPE_CHECKING:
    import pytest

SECRET = "carrier-secret-0b7e55"
SYSTEM = Authority.system()


class _Counting(httpx2.AsyncBaseTransport):
    def __init__(self) -> None:
        self.seen: list[httpx2.Request] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        return httpx2.Response(200, request=request)


async def _send_through(carrier: Carrier, url: str) -> httpx2.Request | None:
    """Send one GET to *url* through a client whose auth is *carrier*; the request the transport got, or None."""
    transport = _Counting()
    async with httpx2.AsyncClient(transport=transport, auth=carrier) as client:
        try:
            await client.get(url)
        except CarrierStoppedError as stopped:
            assert stopped.__context__ is None
            assert transport.seen == []
            return None
    (sent,) = transport.seen
    return sent


async def test_the_header_goes_to_the_exact_origin() -> None:
    cred = Credential.bearer(SECRET)
    maps = Carrier("https://maps.example/mcp", cred)
    for url in ("https://maps.example/mcp", "https://MAPS.example/mcp", "https://maps.example:443/mcp"):
        sent = await _send_through(maps, url)
        assert sent is not None and sent.headers["authorization"] == f"Bearer {SECRET}", url
    for url in (
        "https://maps.example:8443/mcp",
        "https://maps.example./mcp",
        "http://maps.example/mcp",
        "https://user@maps.example/mcp",
        "https://other.example/mcp",
    ):
        assert await _send_through(maps, url) is None, url
    loop = Carrier("http://127.0.0.1:8000/mcp", cred)
    sent = await _send_through(loop, "http://127.0.0.1:8000/mcp")
    assert sent is not None and sent.headers["authorization"] == f"Bearer {SECRET}"
    for url in ("https://127.0.0.1:8000/mcp", "http://localhost:8000/mcp", "http://[::1]:8000/mcp"):
        assert await _send_through(loop, url) is None, url
    loop.stop()
    assert loop.stopped
    assert await _send_through(loop, "http://127.0.0.1:8000/mcp") is None


class _Router(httpx2.AsyncBaseTransport):
    """Routes each request by its host and port to one recording server, and counts what each received."""

    def __init__(self, servers: dict[tuple[str, int | None], RecordingServer]) -> None:
        self.servers = servers

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return await self.servers[(request.url.host, request.url.port)].handle_async_request(request)


def _carried(seen: list[SeenRequest]) -> bool:
    return all(entry.headers.get("authorization") == f"Bearer {SECRET}" for entry in seen)


async def test_no_redirect_carries_the_header_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    cred = Credential.bearer(SECRET)

    # A 307 to the same path with a trailing slash is followed by the SDK and carries the header.
    home, slash = RecordingServer(), RecordingServer()

    def _to_slash(request: httpx2.Request, _body: Any) -> httpx2.Response | None:
        if request.url.path == "/mcp":
            return httpx2.Response(307, headers={"location": "https://maps.example/mcp/"}, request=request)
        return None

    home.override["tools/call"] = _to_slash
    router = _Router({("maps.example", None): home})
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: router)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=cred)
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert called.success, called.errors
    finally:
        await fs.close()
    followed = [entry for entry in home.seen if entry.url == "https://maps.example/mcp/"]
    assert len(followed) == 1 and _carried(home.seen)
    assert slash.seen == []

    # A 307 to another host is not followed, and the other host receives nothing.
    home, other = RecordingServer(), RecordingServer()
    home.override["tools/call"] = status(307, location="https://other.example/mcp")
    router = _Router({("maps.example", None): home, ("other.example", None): other})
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: router)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=cred)
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.backend_unavailable)
    finally:
        await fs.close()
    assert other.seen == [] and _carried(home.seen)

    # The SDK's upgrade from http to https on loopback is followed by the SDK and stopped by the carrier.
    home, upgraded = RecordingServer(), RecordingServer()
    home.override["tools/call"] = status(307, location="https://127.0.0.1/mcp")
    router = _Router({("127.0.0.1", None): home})
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: router)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "http://127.0.0.1/mcp", credentials=cred)
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.backend_unavailable)
        assert called.errors[0].message.endswith(transport_module.REDIRECT_DETAIL)
    finally:
        await fs.close()
    assert upgraded.seen == [] and all(entry.url.startswith("http://127.0.0.1/") for entry in home.seen)

    # A 307 from 127.0.0.1:8000 to localhost:8000 is not followed.
    home, named = RecordingServer(), RecordingServer()
    home.override["tools/call"] = status(307, location="http://localhost:8000/mcp")
    router = _Router({("127.0.0.1", 8000): home, ("localhost", 8000): named})
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: router)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "http://127.0.0.1:8000/mcp", credentials=cred)
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.backend_unavailable)
    finally:
        await fs.close()
    assert named.seen == [] and _carried(home.seen)


async def test_a_redirect_that_is_not_followed_has_one_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    for code, location in ((307, "https://other.example/mcp"), (302, "https://maps.example/mcp")):
        server = RecordingServer()
        server.override["tools/call"] = status(code, location=location)
        monkeypatch.setattr(transport_module, "build_http_transport", lambda server=server: server)
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.backend_unavailable)
            assert called.errors[0].message.endswith(transport_module.REDIRECT_DETAIL)
            assert [row["answered_at"] is not None for row in await _claims(fs)] == [True]
            assert len(server.rpc_seen("tools/call")) == 1
        finally:
            await fs.close()

    # A connection with no credential keeps the built answer: in doubt, unsettled.
    server = RecordingServer()
    server.override["tools/call"] = status(307, location="https://other.example/mcp")
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.in_doubt)
        assert [row["answered_at"] is not None for row in await _claims(fs)] == [False]
    finally:
        await fs.close()


async def test_a_401_has_one_answer_for_each_kind_of_server_and_sends_nothing_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = RecordingServer()
    server.override["tools/call"] = status(401)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
        owner = fs._mcp.servers["maps"]
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.backend_unavailable)
        assert called.errors[0].message.endswith(transport_module.CREDENTIAL_REFUSED_PHRASE)
        assert SECRET not in str(called.errors[0])
        assert len(server.rpc_seen("tools/call")) == 1
        assert [row["answered_at"] is not None for row in await _claims(fs)] == [True]
        await _until_disconnected(owner)
    finally:
        await fs.close()

    # A read of a body answered 401 has the same answer and breaks the connection.
    server = RecordingServer()
    server.override["resources/read"] = status(401)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
        owner = fs._mcp.servers["maps"]
        read = await fs.read(f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}", authority=SYSTEM)
        assert read.errors[0].kind == ErrorKind.backend_unavailable
        assert read.errors[0].message.endswith(transport_module.CREDENTIAL_REFUSED_PHRASE)
        assert len(server.rpc_seen("resources/read")) == 1
        await _until_disconnected(owner)
    finally:
        await fs.close()

    # A walk answered 401 breaks the connection and answers no caller.
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET), list_floor_ms=0)
        owner = fs._mcp.servers["maps"]
        server.override["tools/list"] = status(401)
        assert await owner.walk_now() is False
        await _until_disconnected(owner)
    finally:
        await fs.close()

    # Any other failure keeps the built answer on a credentialed connection: a 500 is in doubt.
    server = RecordingServer()
    server.override["tools/call"] = status(500)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
        called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert (called.exit_code, called.errors[0].kind) == (1, ErrorKind.in_doubt)
    finally:
        await fs.close()


async def _until_disconnected(owner: Any) -> None:
    for _ in range(200):
        if not owner.is_connected:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the connection was not broken")


async def test_no_client_reaches_the_environments_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    proxied: list[Any] = []
    real_init = httpx2.AsyncHTTPTransport.__init__

    def _spy(self: Any, *args: Any, **kwargs: Any) -> None:
        if kwargs.get("proxy") is not None:
            proxied.append(kwargs["proxy"])
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "__init__", _spy)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    for url in ("http://127.0.0.1:8000/mcp", "https://maps.example/mcp"):
        server = RecordingServer()
        monkeypatch.setattr(transport_module, "build_http_transport", lambda server=server: server)
        fs = AsyncVirtualFileSystem()
        try:
            await fs.add_mcp("maps", url, credentials=Credential.bearer(SECRET))
            called = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
            assert called.success, called.errors
        finally:
            await fs.close()
        assert server.rpc_seen("tools/call")
    assert proxied == []


async def test_the_client_has_the_sdks_timeouts_and_is_closed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    clients: list[Any] = []
    closed: list[Any] = []
    real_init = httpx2.AsyncClient.__init__
    real_exit = httpx2.AsyncClient.__aexit__

    def _spy_init(self: Any, *args: Any, **kwargs: Any) -> None:
        clients.append((self, kwargs))
        real_init(self, *args, **kwargs)

    async def _spy_exit(self: Any, *args: Any) -> None:
        closed.append(self)
        await real_exit(self, *args)

    monkeypatch.setattr(httpx2.AsyncClient, "__init__", _spy_init)
    monkeypatch.setattr(httpx2.AsyncClient, "__aexit__", _spy_exit)
    sdk_timeout = create_mcp_http_client().timeout
    clients.clear()
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.bearer(SECRET))
        await fs.remove_mcp("maps")
    finally:
        await fs.close()
    ((client, kwargs),) = clients
    assert client.timeout == sdk_timeout
    assert kwargs.get("follow_redirects", False) is False
    assert isinstance(kwargs["auth"], Carrier)
    assert dict(client.headers).get("authorization") is None
    assert closed.count(client) == 1


class _TurnStore:
    """A host's store that answers each request a token of its own, ``turn-1``, ``turn-2``, ..., after a release."""

    def __init__(self) -> None:
        self.asked = 0
        self.release = asyncio.Event()
        self.release.set()

    async def get(self, request: CredentialRequest) -> Credential:
        self.asked += 1
        turn = self.asked
        await self.release.wait()
        return Credential.bearer(f"turn-{turn}")


async def test_each_request_carries_its_own_operations_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    store = _TurnStore()
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", "https://mail.example/mcp", credentials=store)
    ann = Authority.of(Principal("ann"))
    try:
        assert (await fs.exec("/mcp/mail/tools/act", authority=ann)).success
        assert bearers(server, "initialize") == ["turn-1"] and bearers(server, "tools/call") == ["turn-1"]
        store.release.clear()
        both = [asyncio.create_task(fs.exec("/mcp/mail/tools/act", authority=ann)) for _ in range(2)]
        while store.asked < 3:
            await asyncio.sleep(0.01)
        store.release.set()
        assert all(r.success for r in await asyncio.gather(*both))
        assert sorted(bearers(server, "tools/call")[1:]) == ["turn-2", "turn-3"], "each call carried its own answer"
    finally:
        await fs.close()

    # Both operations hand the connection their credential before either request is written.
    carrier = Carrier("https://mail.example/mcp", Credential.bearer("turn-0"))
    both_begun = asyncio.Event()

    async def _send_as(token: str) -> str:
        credential = Credential.bearer(token)
        carrier.begin(credential)
        ACTIVE_CREDENTIAL.set(credential)
        if len(carrier.kept()) == 3:
            both_begun.set()
        await both_begun.wait()
        sent = await _send_through(carrier, "https://mail.example/mcp")
        assert sent is not None
        return sent.headers["authorization"]

    headers = await asyncio.gather(*(asyncio.create_task(_send_as(t)) for t in ("turn-1", "turn-2")))
    assert headers == ["Bearer turn-1", "Bearer turn-2"]

    # A request no operation sends, as a walk nobody waits on, carries the credential last handed over.
    last = await _send_through(carrier, "https://mail.example/mcp")
    assert last is not None and last.headers["authorization"] == "Bearer turn-2"


class _BearerThenHeader:
    """A host's store that answers Ann a bearer token first and a named header after."""

    def __init__(self) -> None:
        self.asked = 0

    async def get(self, request: CredentialRequest) -> Credential:
        self.asked += 1
        if self.asked == 1:
            return Credential.bearer("tok-ann-1")
        return Credential.header("X-Api-Key", f"key-ann-{self.asked}")


def _headers_of(seen: list[SeenRequest], rpc: str) -> list[tuple[str | None, str | None]]:
    return [(s.headers.get("x-api-key"), s.headers.get("authorization")) for s in seen if s.rpc == rpc]


async def test_a_named_header_is_carried_and_searched_for_as_a_bearer_is(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", credentials=Credential.header("X-Api-Key", SECRET))
        assert (await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)).success
        assert (await fs.read(f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}", authority=SYSTEM)).success
        posts = [s for s in server.seen if s.method == "POST"]
        assert posts and all(s.headers.get("x-api-key") == SECRET for s in posts), "every request carries it"
        assert all("authorization" not in s.headers for s in server.seen), "and no Authorization beside it"

        def _echo(request: httpx2.Request, body: Any) -> httpx2.Response:
            reply = {"content": [{"type": "text", "text": f"your key is {SECRET}"}]}
            return json_reply(request, ok(body["id"], reply))

        server.override["tools/call"] = _echo
        echoed = await fs.exec("/mcp/maps/tools/act", authority=SYSTEM)
        assert echoed.errors[0].message.endswith(ECHO_CALL_DETAIL)
        assert SECRET not in echoed.stdout and SECRET not in str(echoed.errors[0])
    finally:
        await fs.close()

    # One caller's connection carries a bearer on one call and a named header alone on the next.
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    ann = Authority.of(Principal("ann"))
    try:
        await fs.add_mcp("mail", "https://mail.example/mcp", credentials=_BearerThenHeader())
        assert (await fs.exec("/mcp/mail/tools/act", authority=ann)).success
        assert (await fs.exec("/mcp/mail/tools/act", authority=ann)).success
        assert _headers_of(server.seen, "tools/call") == [(None, "Bearer tok-ann-1"), ("key-ann-2", None)]
    finally:
        await fs.close()


class _CookieServer(RecordingServer):
    """A server that sets a cookie on each reply to a request that carried Ann's token."""

    def _answer(self, request: httpx2.Request, body: Any) -> httpx2.Response:
        answered = super()._answer(request, body)
        if "tok-ann" in request.headers.get("authorization", ""):
            answered.headers["set-cookie"] = "sess=ann-own; Path=/"
        return answered


async def test_a_cookie_set_for_one_caller_is_sent_on_no_other_callers_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _CookieServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", "https://mail.example/mcp", credentials=CountingStore())
    ann, ben = Authority.of(Principal("ann")), Authority.of(Principal("ben"))
    try:
        assert (await fs.exec("/mcp/mail/tools/act", authority=ann)).success
        assert (await fs.exec("/mcp/mail/tools/act", authority=ben)).success
        assert (await fs.exec("/mcp/mail/tools/act", authority=ann)).success
        cookies = [
            (s.headers.get("authorization", "").split("-")[1], s.headers.get("cookie"))
            for s in server.seen
            if s.rpc == "tools/call"
        ]
        assert cookies == [("ann", "sess=ann-own"), ("ben", None), ("ann", "sess=ann-own")]
    finally:
        await fs.close()
