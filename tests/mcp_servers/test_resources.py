"""Resource body reads, URI-derived ids, refusals, reconnect joining, ranges, bytes, and collisions."""

from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

import mcp.types as types
from mcp.server.caching import CacheHint
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import MCPError

from mcp import Client
from tests.support.mcp_http import RESOURCE_URI, RecordingServer, json_reply, ok
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.snapshot import MANIFEST_CELL_BUDGET, build_snapshot, resource_id_of
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    import httpx2
    import pytest

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))


def _patch_server(monkeypatch: pytest.MonkeyPatch, factory: Callable[[Any], Server[Any]]) -> None:
    @asynccontextmanager
    async def _open(target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(factory(target), cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)


async def test_a_body_is_one_request_for_a_caller_at_read(monkeypatch: pytest.MonkeyPatch) -> None:
    read_calls = 0
    input_calls = 0

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[
                types.Resource(uri="maps://doc", name="doc", mime_type="text/plain", size=5),
                types.Resource(uri="maps://ask", name="ask", mime_type="text/plain"),
            ]
        )

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> Any:
        nonlocal read_calls, input_calls
        uri = str(params.uri)
        if uri == "maps://ask":
            input_calls += 1
            return types.InputRequiredResult(
                input_requests={
                    "r1": types.ListRootsRequest(),
                },
                request_state="s1",
            )
        read_calls += 1
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text=f"v{read_calls}")]
        )

    hints: Any = {"resources/read": CacheHint(ttl_ms=60_000)}
    srv = Server(
        "maps",
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
        cache_hints=hints,
    )
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.add_mcp("maps", "https://maps.example/mcp")
        doc_path = f"/mcp/maps/resources/{resource_id_of('maps://doc')}"
        ask_path = f"/mcp/maps/resources/{resource_id_of('maps://ask')}"

        # Caller at list causes zero requests.
        await fs.grant(doc_path, "alice", "list", authority=SYSTEM)
        assert not (await fs.read(doc_path, authority=ALICE)).success
        assert (await fs.stat(doc_path, authority=ALICE)).success
        assert read_calls == 0

        # Caller at read: stat causes zero requests; each read sends one request (never cached by SDK).
        await fs.grant(doc_path, "alice", "read", authority=SYSTEM)
        assert (await fs.stat(doc_path, authority=ALICE)).success
        assert read_calls == 0

        first = await fs.read(doc_path, authority=ALICE)
        second = await fs.read(doc_path, authority=ALICE)
        assert first.success and first.one().content == "v1"
        assert second.success and second.one().content == "v2"
        assert read_calls == 2

        # A reply asking for input asks once and answers vfs.unsupported.
        await fs.grant(ask_path, "alice", "read", authority=SYSTEM)
        asked = await fs.read(ask_path, authority=ALICE)
        assert not asked.success and asked.errors[0].kind is ErrorKind.unsupported
        assert input_calls == 1
    finally:
        await fs.close()


async def test_a_grant_follows_the_uri_when_the_list_is_reordered(monkeypatch: pytest.MonkeyPatch) -> None:
    order = [0]

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        items = [
            types.Resource(uri="maps://alpha", name="alpha", mime_type="text/plain"),
            types.Resource(uri="maps://beta", name="beta", mime_type="text/plain"),
        ]
        if order[0] % 2 == 1:
            items.reverse()
        return types.ListResourcesResult(resources=items)

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        uri = str(params.uri)
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text=f"body:{uri}")]
        )

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.add_mcp("maps", "https://maps.example/mcp")
        alpha_path = f"/mcp/maps/resources/{resource_id_of('maps://alpha')}"
        beta_path = f"/mcp/maps/resources/{resource_id_of('maps://beta')}"
        await fs.grant(alpha_path, "alice", "read", authority=SYSTEM)

        assert (await fs.read(alpha_path, authority=ALICE)).one().content == "body:maps://alpha"
        assert not (await fs.read(beta_path, authority=ALICE)).success

        # Reorder the list and re-walk: alpha_path still maps to maps://alpha, never beta!
        order[0] = 1
        assert await fs._mcp.servers["maps"].walk_now() is True
        assert (await fs.read(alpha_path, authority=ALICE)).one().content == "body:maps://alpha"
        assert not (await fs.read(beta_path, authority=ALICE)).success
    finally:
        await fs.close()


async def test_the_refusals_of_a_body(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    drop_next = False
    fail_connect = False

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[
                types.Resource(uri="maps://empty", name="empty"),
                types.Resource(uri="maps://two", name="two"),
                types.Resource(uri="maps://big", name="big"),
                types.Resource(uri="maps://err", name="err"),
                types.Resource(uri="maps://drop", name="drop"),
            ]
        )

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        uri = str(params.uri)
        if uri == "maps://empty":
            return types.ReadResourceResult(contents=[])
        if uri == "maps://two":
            return types.ReadResourceResult(
                contents=[
                    types.TextResourceContents(uri=uri, mime_type="text/plain", text="a"),
                    types.TextResourceContents(uri=uri, mime_type="text/plain", text="b"),
                ]
            )
        if uri == "maps://big":
            return types.ReadResourceResult(
                contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text="x" * 200)]
            )
        if uri == "maps://err":
            raise MCPError(code=-32002, message="gone")
        if drop_next:
            raise MCPError(code=-32000, message="Connection closed")
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text="ok")]
        )

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        if fail_connect:
            raise OSError("still down")
        srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", resource_bytes=64)

        empty_res = await fs.read(f"/mcp/maps/resources/{resource_id_of('maps://empty')}", authority=SYSTEM)
        assert not empty_res.success and empty_res.errors[0].kind is ErrorKind.unsupported

        two_res = await fs.read(f"/mcp/maps/resources/{resource_id_of('maps://two')}", authority=SYSTEM)
        assert not two_res.success and two_res.errors[0].kind is ErrorKind.unsupported

        big_res = await fs.read(f"/mcp/maps/resources/{resource_id_of('maps://big')}", authority=SYSTEM)
        assert not big_res.success and big_res.errors[0].kind is ErrorKind.budget_exhausted

        err_res = await fs.read(f"/mcp/maps/resources/{resource_id_of('maps://err')}", authority=SYSTEM)
        assert not err_res.success and err_res.errors[0].kind is ErrorKind.backend_unavailable
        assert "the server refused the read" in err_res.errors[0].message

        # Break connection, fail reconnect once so backoff blocks the next read before eligible instant.
        drop_next = True
        drop_path = f"/mcp/maps/resources/{resource_id_of('maps://drop')}"
        assert not (await fs.read(drop_path, authority=SYSTEM)).success
        fail_connect = True
        assert not (await fs.read(drop_path, authority=SYSTEM)).success
        # Inside 250ms backoff window -> immediate backend_unavailable.
        blocked = await fs.read(drop_path, authority=SYSTEM)
        assert not blocked.success and blocked.errors[0].kind is ErrorKind.backend_unavailable
    finally:
        await fs.close()


async def test_a_read_after_a_break_joins_the_new_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    connects = 0
    reconnect_entered = asyncio.Event()
    allow_reconnect = asyncio.Event()
    drop_next = [False]

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://r", name="r")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        if drop_next[0]:
            drop_next[0] = False
            raise MCPError(code=-32000, message="Connection closed")
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=str(params.uri), mime_type="text/plain", text="joined")]
        )

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        nonlocal connects
        connects += 1
        if connects == 2:
            reconnect_entered.set()
            await allow_reconnect.wait()
        srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://r')}"
        drop_next[0] = True
        assert not (await fs.read(res_path, authority=SYSTEM)).success

        # Two concurrent reads after break share the single reconnect attempt and both succeed.
        r1 = asyncio.create_task(fs.read(res_path, authority=SYSTEM))
        await asyncio.wait_for(reconnect_entered.wait(), timeout=2.0)
        r2 = asyncio.create_task(fs.read(res_path, authority=SYSTEM))
        await asyncio.sleep(0)
        allow_reconnect.set()
        a1, a2 = await asyncio.gather(r1, r2)
        assert a1.success and a1.one().content == "joined"
        assert a2.success and a2.one().content == "joined"
        assert connects == 2
    finally:
        await fs.close()


async def test_a_servers_error_marks_the_snapshot_due(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    walks = 0

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        nonlocal walks
        walks += 1
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://stale", name="stale")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        raise MCPError(code=-32002, message="Resource not found")

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=60_000)
        assert walks == 1
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://stale')}"
        failed = await fs.read(res_path, authority=SYSTEM)
        assert not failed.success and failed.errors[0].kind is ErrorKind.backend_unavailable
        assert "the server refused the read" in failed.errors[0].message

        # Even inside the 60s floor, the next snapshot read triggers a walk because the error marked it due.
        await fs.ls("/mcp/maps/resources", authority=SYSTEM)
        for _ in range(50):
            if walks == 2:
                break
            await asyncio.sleep(0.005)
        assert walks == 2
    finally:
        await fs.close()


async def test_refused_reads_force_at_most_one_walk_a_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    counts = {"tools/list": 0, "resources/list": 0, "resources/read": 0}

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        counts["tools/list"] += 1
        return types.ListToolsResult(tools=[types.Tool(name="t", input_schema={"type": "object"})])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        counts["resources/list"] += 1
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://kept", name="kept")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        counts["resources/read"] += 1
        raise MCPError(code=-32603, message="backing file unreadable")

    srv = Server(
        "maps", on_list_tools=on_list_tools, on_list_resources=on_list_resources, on_read_resource=on_read_resource
    )
    _patch_server(monkeypatch, lambda _t: srv)

    async def refuse_then_list() -> None:
        failed = await fs.read(res_path, authority=SYSTEM)
        assert not failed.success and "the server refused the read" in failed.errors[0].message
        await fs.ls("/mcp/maps/resources", authority=SYSTEM)
        for _ in range(20):
            await asyncio.sleep(0.005)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=60_000)
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://kept')}"
        counts.update({"tools/list": 0, "resources/list": 0})

        # The first refusal is noticed by one walk at once; nine more inside the floor walk nothing.
        for _ in range(10):
            await refuse_then_list()
        assert counts == {"tools/list": 1, "resources/list": 1, "resources/read": 10}

        # The due mark is kept, so the first verb past the floor walks once more.
        now[0] += 60.0
        await fs.ls("/mcp/maps/resources", authority=SYSTEM)
        for _ in range(20):
            await asyncio.sleep(0.005)
        assert counts["resources/list"] == 2
        for _ in range(5):
            await refuse_then_list()
        assert counts == {"tools/list": 2, "resources/list": 2, "resources/read": 15}
    finally:
        await fs.close()


async def test_a_range_a_body_of_bytes_and_a_zero_size(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_bytes = b"\x00\x01\x02\x03\x04\x05\x06\x07"

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[
                types.Resource(uri="maps://bin", name="bin", mime_type="application/octet-stream", size=len(raw_bytes)),
                types.Resource(uri="maps://empty_file", name="empty_file", mime_type="text/plain", size=0),
                types.Resource(uri="maps://text", name="text", mime_type="text/plain", size=11),
            ]
        )

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        uri = str(params.uri)
        if uri == "maps://bin":
            return types.ReadResourceResult(
                contents=[
                    types.BlobResourceContents(
                        uri=uri,
                        mime_type="application/octet-stream",
                        blob=base64.b64encode(raw_bytes).decode("ascii"),
                    )
                ]
            )
        if uri == "maps://empty_file":
            return types.ReadResourceResult(
                contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text="")]
            )
        return types.ReadResourceResult(
            contents=[types.TextResourceContents(uri=uri, mime_type="text/plain", text="hello world")]
        )

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        bin_path = f"/mcp/maps/resources/{resource_id_of('maps://bin')}"
        zero_path = f"/mcp/maps/resources/{resource_id_of('maps://empty_file')}"
        text_path = f"/mcp/maps/resources/{resource_id_of('maps://text')}"

        # Explicit zero size reported by stat and in index.
        zero_stat = await fs.stat(zero_path, authority=SYSTEM)
        assert zero_stat.success and zero_stat.one().size_bytes == 0
        assert "size_bytes" in zero_stat.one().populated
        index = (await fs.read("/mcp/maps/resources/index", authority=SYSTEM)).one().content or ""
        assert "maps://empty_file  empty_file  text/plain  0" in index

        # Bytes body whole and ranged.
        whole_bin = await fs.read(bin_path, authority=SYSTEM)
        assert whole_bin.success and whole_bin.one().data == raw_bytes
        assert whole_bin.one().mime_type == "application/octet-stream"
        ranged_bin = await fs.read(bin_path, range=(2, 4), authority=SYSTEM)
        assert ranged_bin.success and ranged_bin.one().data == b"\x02\x03\x04\x05"
        assert (ranged_bin.one().range_start, ranged_bin.one().range_length) == (2, 4)

        # Text body ranged.
        ranged_text = await fs.read(text_path, range=(6, 5), authority=SYSTEM)
        assert ranged_text.success and ranged_text.one().content == "world"
        assert (ranged_text.one().range_start, ranged_text.one().range_length) == (6, 5)
    finally:
        await fs.close()


def test_two_uris_that_share_a_name_leave_the_second_out() -> None:
    snap = build_snapshot(
        server="maps",
        tools=(),
        resources=(
            {"uri": "maps://first", "name": "first"},
            {"uri": "maps://second", "name": "second"},
            {"uri": "maps://unique", "name": "unique"},
        ),
        templates=(),
        prompts=(),
        taken_at=0.0,
        min_ttl_ms=0,
        uri_namer=lambda uri: "aaaaaaaaaaaaaaaa" if uri in ("maps://first", "maps://second") else "bbbbbbbbbbbbbbbb",
    )
    assert snap.resource_ids == ("aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb")
    assert snap.resources["aaaaaaaaaaaaaaaa"].uri == "maps://first"
    assert snap.resources["bbbbbbbbbbbbbbbb"].uri == "maps://unique"
    assert snap.dropped.resources == 1


def test_decode_resource_reply_blob_bounds_and_unknown_item() -> None:
    sdk = transport_module.require_mcp_sdk()

    class _FakeReply:
        def __init__(self, contents: list[Any]) -> None:
            self.contents = contents

    # Fast upper-bound rejection before base64 decoding.
    huge_b64 = "A" * 100
    fast_over = transport_module.decode_resource_reply(
        sdk,
        _FakeReply([types.BlobResourceContents(uri="maps://b", blob=huge_b64)]),
        resource_bytes=10,
    )
    assert fast_over.error_kind is ErrorKind.budget_exhausted

    # Invalid base64 blob returns backend_unavailable.
    bad_b64 = transport_module.decode_resource_reply(
        sdk,
        _FakeReply([types.BlobResourceContents(uri="maps://b", blob="!!!not-base64!!!")]),
        resource_bytes=64,
    )
    assert bad_b64.error_kind is ErrorKind.backend_unavailable

    # Borderline blob that passes the -2 pre-check but exceeds resource_bytes after decoding.
    border_raw = b"012345"  # 6 bytes -> 8 base64 chars -> (8*3)//4 - 2 = 4 <= 5, decoded 6 > 5
    border_over = transport_module.decode_resource_reply(
        sdk,
        _FakeReply([types.BlobResourceContents(uri="maps://b", blob=base64.b64encode(border_raw).decode("ascii"))]),
        resource_bytes=5,
    )
    assert border_over.error_kind is ErrorKind.budget_exhausted

    # Hostile mimeType on text and blob replies is cleaned, capped, and falls back when stripped empty.
    dirty_mime = "text/plain\x07\x1b[31m\u202e\n" + "z" * (MANIFEST_CELL_BUDGET + 40)
    cleaned_text = transport_module.decode_resource_reply(
        sdk,
        _FakeReply([types.TextResourceContents(uri="maps://t", mime_type=dirty_mime, text="hi")]),
        resource_bytes=64,
    )
    assert cleaned_text.mime_type is not None
    assert len(cleaned_text.mime_type) == MANIFEST_CELL_BUDGET
    assert cleaned_text.mime_type.endswith("...")
    assert not any(ch in cleaned_text.mime_type for ch in ("\x07", "\x1b", "\u202e", "\n"))

    empty_text_mime = transport_module.decode_resource_reply(
        sdk,
        _FakeReply([types.TextResourceContents(uri="maps://t", mime_type="\x07\u202e", text="hi")]),
        resource_bytes=64,
    )
    assert empty_text_mime.mime_type == "text/plain"

    empty_blob_mime = transport_module.decode_resource_reply(
        sdk,
        _FakeReply(
            [
                types.BlobResourceContents(
                    uri="maps://b",
                    mime_type="\x07\u202e",
                    blob=base64.b64encode(b"abc").decode("ascii"),
                )
            ]
        ),
        resource_bytes=64,
    )
    assert empty_blob_mime.mime_type == "application/octet-stream"

    # Unknown content item type returns unsupported.
    unknown = transport_module.decode_resource_reply(sdk, _FakeReply([object()]), resource_bytes=64)
    assert unknown.error_kind is ErrorKind.unsupported


async def test_failed_forced_walk_obeys_list_floor_ms(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    walk_calls = 0
    fail_list = [False]

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        nonlocal walk_calls
        walk_calls += 1
        if fail_list[0]:
            raise MCPError(code=-32603, message="list temporarily down")
        return types.ListResourcesResult(resources=[types.Resource(uri="maps://gone", name="gone")])

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        raise MCPError(code=-32002, message="Resource not found")

    srv = Server("maps", on_list_resources=on_list_resources, on_read_resource=on_read_resource)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=30_000)
        assert walk_calls == 1
        owner = fs._mcp.servers["maps"]
        res_path = f"/mcp/maps/resources/{resource_id_of('maps://gone')}"

        # A server error reply marks the snapshot forced-due despite list_floor_ms.
        refused = await fs.read(res_path, authority=SYSTEM)
        assert not refused.success and refused.errors[0].kind is ErrorKind.backend_unavailable

        # Next listing triggers the forced walk, which fails.
        fail_list[0] = True
        await fs.ls("/mcp/maps/resources", authority=SYSTEM)
        for _ in range(50):
            if walk_calls >= 2 and not owner.is_walking:
                break
            await asyncio.sleep(0)
        assert walk_calls == 2 and owner.last_walk_failed is True

        # Subsequent listings before list_floor_ms must NOT retry-storm.
        for _ in range(5):
            now[0] += 1.0
            await fs.ls("/mcp/maps/resources", authority=SYSTEM)
            await asyncio.sleep(0)
        assert walk_calls == 2

        # Once list_floor_ms passes, a listing triggers one new walk and recovers.
        fail_list[0] = False
        now[0] += 35.0
        await fs.ls("/mcp/maps/resources", authority=SYSTEM)
        for _ in range(50):
            if walk_calls >= 3 and not owner.is_walking:
                break
            await asyncio.sleep(0)
        assert walk_calls == 3 and owner.last_walk_failed is False
    finally:
        await fs.close()


async def test_a_malformed_reply_to_a_read_leaves_another_callers_call_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards a connection every caller shares, broken by the one resource whose reply no client can read."""
    call_arrived, answer_call = asyncio.Event(), asyncio.Event()

    class _HoldsCalls(RecordingServer):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            response = await super().handle_async_request(request)
            if self.seen[-1].rpc == "tools/call":
                call_arrived.set()
                await answer_call.wait()
            return response

    server = _HoldsCalls()
    server.override["resources/read"] = lambda request, body: json_reply(
        request, ok(body["id"], {"contents": [{"text": 5}]})
    )
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        calling = asyncio.create_task(fs.exec("/mcp/maps/tools/act", authority=SYSTEM))
        await call_arrived.wait()
        read = await fs.read(f"/mcp/maps/resources/{resource_id_of(RESOURCE_URI)}", authority=SYSTEM)
        answer_call.set()
        called = await calling
        assert called.success, called.errors
        assert called.stdout == "ok\n"
        assert read.errors[0].kind == ErrorKind.backend_unavailable
        assert transport_module.UNREADABLE_REPLY_DETAIL in read.errors[0].message
        assert fs._mcp.servers["maps"].is_connected
    finally:
        answer_call.set()
        await fs.close()
