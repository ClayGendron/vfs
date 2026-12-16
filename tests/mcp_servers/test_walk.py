"""Snapshot walk, pagination, filtering, TTL/floor, offload, and non-blocking refresh tests."""

from __future__ import annotations

import asyncio
import collections
import logging
import tracemalloc
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import mcp.types as types
import pytest
from mcp.server.caching import CacheHint
from mcp.server.lowlevel.server import Server
from mcp.shared.exceptions import MCPError

from mcp import Client
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import snapshot as snapshot_module
from vfs.mcp_servers.snapshot import MCP_CONNECT_MS, MCP_DESCRIPTOR_BYTES, MCP_MAX_TTL_MS, MCP_SNAPSHOT_OFFLOAD_BYTES

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable


def _tool(name: str, description: str | None = None) -> types.Tool:
    return types.Tool(name=name, description=description, input_schema={"type": "object"})


def _patch_server(monkeypatch: pytest.MonkeyPatch, factory: Callable[[Any], Server[Any]]) -> None:
    @asynccontextmanager
    async def _open(target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(factory(target), cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)


async def test_only_declared_lists_are_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    counts: collections.Counter[str] = collections.Counter()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool("only")])

    srv = Server("tools-only", on_list_tools=on_list_tools)

    @asynccontextmanager
    async def _counting_open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            orig_send = client.session.send_request

            async def _spy(request: Any, *args: Any, **kwargs: Any) -> Any:
                counts[getattr(request, "method", type(request).__name__)] += 1
                return await orig_send(request, *args, **kwargs)

            client.session.send_request = _spy  # type: ignore[method-assign]
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _counting_open)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("bare", "https://bare.example/mcp")
        assert dict(counts) == {"tools/list": 1}
        assert (await fs.ls("/mcp/bare/tools", authority=Authority.system())).paths == ("/mcp/bare/tools/only",)
        assert (await fs.ls("/mcp/bare/prompts", authority=Authority.system())).paths == ()
        assert (await fs.ls("/mcp/bare/resources", authority=Authority.system())).paths == (
            "/mcp/bare/resources/index",
        )
    finally:
        await fs.close()


async def test_a_walk_is_rejected_whole(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    mode = ["ok"]
    page_limit_orig = owner_module.MCP_LIST_PAGES

    async def on_list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        m = mode[0]
        if m == "ok":
            return types.ListToolsResult(tools=[_tool("good")])
        if m == "repeat_cursor":
            return types.ListToolsResult(tools=[_tool("a")], next_cursor="same")
        if m == "empty_page":
            return types.ListToolsResult(tools=[], next_cursor="p2")
        if m == "too_many_pages":
            idx = int(params.cursor) if params and params.cursor else 0
            return types.ListToolsResult(tools=[_tool(f"p{idx}")], next_cursor=str(idx + 1))
        if m == "error":
            raise MCPError(code=-32603, message="boom")
        if m == "timeout":
            now[0] += (MCP_CONNECT_MS / 1000.0) + 1.0
            return types.ListToolsResult(tools=[_tool("a")], next_cursor="next")
        if m == "oversize_cat":
            return types.ListToolsResult(tools=[_tool("big", description="x" * 2048)])
        return types.ListToolsResult(tools=[_tool("good")])

    srv = Server("maps", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=10_000, catalogue_bytes=1024)
        owner = fs._mcp.servers["maps"]
        initial_snap = owner.snapshot
        assert initial_snap.tool_names == ("good",)

        monkeypatch.setattr(owner_module, "MCP_LIST_PAGES", 3)
        for cause in ("repeat_cursor", "empty_page", "too_many_pages", "error", "timeout", "oversize_cat"):
            mode[0] = cause
            caplog.clear()
            with caplog.at_level(logging.WARNING, logger="vfs.mcp_servers"):
                ok = await owner.walk_now()
            assert ok is False, f"expected walk rejection for {cause}"
            assert owner.snapshot is initial_snap
            assert owner.last_walk_failed is True
            mcp_warnings = [r for r in caplog.records if r.name.startswith("vfs.mcp_servers")]
            # First failure in a failure run logs one WARNING; subsequent failures stay silent until a walk succeeds.
            if cause == "repeat_cursor":
                assert len(mcp_warnings) == 1
            else:
                assert len(mcp_warnings) == 0
        monkeypatch.setattr(owner_module, "MCP_LIST_PAGES", page_limit_orig)
    finally:
        await fs.close()


async def test_an_entry_that_cannot_be_a_path_is_left_out(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    odd_names = (
        "ok_name",
        "a/b",
        "..",
        ".",
        "-rf",
        "two words",
        "caf\u00e9",
        "",
        "x" * 300,
        "dup",
        "dup",
        "line\nbreak",
        " leading",
        "trailing ",
        "cafe\u0301",  # decomposed accent (NFD) rewritten by NFC normalization
        "star\ufe0f",  # contains U+FE0F (Default_Ignorable)
        "\u3164",  # Hangul filler U+3164 (Default_Ignorable)
    )
    oversized_tool = _tool("huge_tool", description="z" * (MCP_DESCRIPTOR_BYTES + 100))

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[*(_tool(n) for n in odd_names), oversized_tool])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[
                types.Resource(uri="maps://dup", name="first"),
                types.Resource(uri="maps://dup", name="second"),
                types.Resource(uri="maps://ok", name="ok"),
            ]
        )

    srv = Server("odd", on_list_tools=on_list_tools, on_list_resources=on_list_resources)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        with caplog.at_level(logging.WARNING, logger="vfs.mcp_servers"):
            await fs.add_mcp("odd", "https://odd.example/mcp")
        listed = await fs.ls("/mcp/odd/tools", authority=Authority.system())
        assert listed.paths == (
            "/mcp/odd/tools/caf\u00e9",
            "/mcp/odd/tools/dup",
            "/mcp/odd/tools/ok_name",
            "/mcp/odd/tools/two words",
        )
        res_listed = await fs.ls("/mcp/odd/resources", authority=Authority.system())
        assert len(res_listed.paths) == 3  # 2 unique resources + index

        warnings = [r for r in caplog.records if r.name.startswith("vfs.mcp_servers") and r.levelno == logging.WARNING]
        assert len(warnings) == 1
        msg = warnings[0].getMessage()
        assert "odd" in msg
        # No peer strings in warning log.
        for secret_peer in ("-rf", "line\nbreak", "leading", "huge_tool", "maps://dup"):
            assert secret_peer not in msg
    finally:
        await fs.close()


async def test_two_reads_past_the_floor_start_one_walk(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    calls = 0
    walk2_entered = asyncio.Event()
    walk2_release = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal calls
        calls += 1
        if calls == 2:
            walk2_entered.set()
            await walk2_release.wait()
        return types.ListToolsResult(tools=[_tool(f"v{calls}")])

    hints: Any = {"tools/list": CacheHint(ttl_ms=60_000)}
    srv = Server("maps", on_list_tools=on_list_tools, cache_hints=hints)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        bad_floor: Any = True
        with pytest.raises(TypeError):
            await fs.add_mcp("bad", "https://maps.example/mcp", list_floor_ms=bad_floor)

        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=10_000)
        assert calls == 1

        # Inside floor (5s < 10s) -> no walk.
        now[0] += 5.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        await asyncio.sleep(0)
        assert calls == 1

        # Past floor (20s > 10s) but inside list TTL (60s) -> held off.
        now[0] += 15.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        await asyncio.sleep(0)
        assert calls == 1

        # Past both floor and TTL -> two reads start exactly one background walk.
        now[0] += 45.0
        r1 = await fs.ls("/mcp/maps/tools", authority=Authority.system())
        await asyncio.wait_for(walk2_entered.wait(), timeout=2.0)
        r2 = await fs.ls("/mcp/maps/tools", authority=Authority.system())
        assert r1.paths == ("/mcp/maps/tools/v1",)
        assert r2.paths == ("/mcp/maps/tools/v1",)
        assert calls == 2
        walk2_release.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        r3 = await fs.ls("/mcp/maps/tools", authority=Authority.system())
        assert r3.paths == ("/mcp/maps/tools/v2",)

        # list_floor_ms=0 is admitted.
        calls_zero = 0

        async def on_zero(ctx: Any, params: Any) -> types.ListToolsResult:
            nonlocal calls_zero
            calls_zero += 1
            return types.ListToolsResult(tools=[_tool(f"z{calls_zero}")])

        _patch_server(monkeypatch, lambda _t: Server("zero", on_list_tools=on_zero))
        await fs.add_mcp("zero", "https://zero.example/mcp", list_floor_ms=0)
        assert calls_zero == 1
        await fs.ls("/mcp/zero/tools", authority=Authority.system())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert calls_zero == 2
    finally:
        await fs.close()


async def test_a_read_is_answered_while_a_walk_hangs(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    calls = 0
    hanging = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            return types.ListToolsResult(tools=[_tool("first")])
        hanging.set()
        await asyncio.Event().wait()
        return types.ListToolsResult(tools=[])  # pragma: no cover

    srv = Server("maps", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=10_000)
        now[0] += 15.0
        listed = await fs.ls("/mcp/maps/tools", authority=Authority.system())
        assert listed.paths == ("/mcp/maps/tools/first",)
        await asyncio.wait_for(hanging.wait(), timeout=2.0)
        listed_again = await fs.ls("/mcp/maps/tools", authority=Authority.system())
        assert listed_again.paths == ("/mcp/maps/tools/first",)
    finally:
        await fs.close()


async def test_a_walk_that_never_ends_is_rejected_and_the_next_one_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    monkeypatch.setattr(owner_module, "MCP_CONNECT_MS", 50)
    calls = 0
    walk3_done = asyncio.Event()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            return types.ListToolsResult(tools=[_tool("v1")])
        if calls == 2:
            await asyncio.Event().wait()
        walk3_done.set()
        return types.ListToolsResult(tools=[_tool("v3")])

    srv = Server("maps", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=10_000)
        owner = fs._mcp.servers["maps"]
        now[0] += 15.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        # Wait for the hanging second walk to time out under MCP_CONNECT_MS (50ms).
        for _ in range(50):
            if owner.last_walk_failed and not owner.is_walking:
                break
            await asyncio.sleep(0.01)
        assert owner.last_walk_failed is True and owner.is_walking is False

        # Move clock past floor; third walk starts and succeeds.
        now[0] += 15.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        await asyncio.wait_for(walk3_done.wait(), timeout=2.0)
        for _ in range(50):
            if owner.snapshot.tool_names == ("v3",):
                break
            await asyncio.sleep(0.005)
        assert (await fs.ls("/mcp/maps/tools", authority=Authority.system())).paths == ("/mcp/maps/tools/v3",)
    finally:
        await fs.close()


async def test_a_failed_walk_is_not_tried_again_before_the_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    calls = 0

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            return types.ListToolsResult(tools=[_tool("v1")])
        if calls == 2:
            raise MCPError(code=-32603, message="temporary error")
        return types.ListToolsResult(tools=[_tool("v3")])

    srv = Server("maps", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp", list_floor_ms=30_000)
        owner = fs._mcp.servers["maps"]
        now[0] += 35.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        for _ in range(50):
            if owner.last_walk_failed and not owner.is_walking:
                break
            await asyncio.sleep(0.005)
        assert calls == 2 and owner.last_walk_failed is True

        # Only 10s elapsed (< 30s floor) -> no retry.
        now[0] += 10.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        await asyncio.sleep(0)
        assert calls == 2

        # Move past 30s floor -> retries and succeeds.
        now[0] += 25.0
        await fs.ls("/mcp/maps/tools", authority=Authority.system())
        for _ in range(50):
            if owner.snapshot.tool_names == ("v3",):
                break
            await asyncio.sleep(0.005)
        assert calls == 3 and owner.last_walk_failed is False
    finally:
        await fs.close()


async def test_a_list_of_several_pages_is_listed_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    names = ["t1", "t2", "t3", "t4", "t5"]

    async def on_list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        start = int(params.cursor) if params and params.cursor else 0
        nxt = str(start + 2) if start + 2 < len(names) else None
        return types.ListToolsResult(tools=[_tool(n) for n in names[start : start + 2]], next_cursor=nxt)

    srv = Server("paged", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("paged", "https://paged.example/mcp")
        listed = await fs.ls("/mcp/paged/tools", authority=Authority.system())
        assert listed.paths == tuple(f"/mcp/paged/tools/{n}" for n in names)
    finally:
        await fs.close()


async def _walk_peak_bytes(monkeypatch: pytest.MonkeyPatch, pages: int, cursor_bytes: int) -> int:
    async def on_list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        idx = int(params.cursor.split(":", 1)[0]) if params and params.cursor else 0
        nxt = f"{idx + 1}:" + "x" * cursor_bytes if idx + 1 < pages else None
        return types.ListToolsResult(tools=[_tool(f"t{idx}")], next_cursor=nxt)

    srv = Server("cursors", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)
    fs = AsyncVirtualFileSystem()
    tracemalloc.start()
    try:
        await fs.add_mcp("cursors", "https://cursors.example/mcp", catalogue_bytes=8192)
        assert len((await fs.ls("/mcp/cursors/tools", authority=Authority.system())).paths) == pages
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
        await fs.close()


@pytest.mark.slow
async def test_a_walk_keeps_no_page_cursor_text(monkeypatch: pytest.MonkeyPatch) -> None:
    cursor_bytes = 1 << 20
    few = await _walk_peak_bytes(monkeypatch, 2, cursor_bytes)
    many = await _walk_peak_bytes(monkeypatch, 16, cursor_bytes)
    # Fourteen more pages of 1 MiB cursors must not raise the walk's peak by more than a few cursors' worth.
    assert many - few < 4 * cursor_bytes


async def test_a_page_that_adds_nothing_rejects_the_walk(monkeypatch: pytest.MonkeyPatch) -> None:
    async def on_list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        if params is None or params.cursor is None:
            return types.ListToolsResult(tools=[_tool("first")], next_cursor="p2")
        return types.ListToolsResult(tools=[], next_cursor="p3")

    srv = Server("empty_mid", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ConnectionError, match="empty_mid: sent a list that was rejected"):
            await fs.add_mcp("empty_mid", "https://empty.example/mcp")
    finally:
        await fs.close()


async def test_a_lifetime_is_clamped_and_a_bad_floor_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    calls = 0

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal calls
        calls += 1
        return types.ListToolsResult(tools=[_tool(f"t{calls}")], ttl_ms=MCP_MAX_TTL_MS * 10)

    srv = Server("ttl", on_list_tools=on_list_tools)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ValueError):
            await fs.add_mcp("ttl", "https://ttl.example/mcp", list_floor_ms=-1)
        with pytest.raises(TypeError):
            await fs.add_mcp("ttl", "https://ttl.example/mcp", list_floor_ms=False)  # type: ignore[arg-type]

        await fs.add_mcp("ttl", "https://ttl.example/mcp", list_floor_ms=1_000)
        owner = fs._mcp.servers["ttl"]
        assert owner.snapshot.min_ttl_ms == MCP_MAX_TTL_MS
        now[0] += (MCP_MAX_TTL_MS / 1000.0) - 1.0
        await fs.ls("/mcp/ttl/tools", authority=Authority.system())
        await asyncio.sleep(0)
        assert calls == 1
        now[0] += 2.0
        await fs.ls("/mcp/ttl/tools", authority=Authority.system())
        for _ in range(50):
            if calls == 2:
                break
            await asyncio.sleep(0.005)
        assert calls == 2
    finally:
        await fs.close()


async def test_a_large_snapshot_is_built_in_one_hop_and_an_unchanged_manual_is_not_built_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hops = 0
    real_offloaded = owner_module.call_offloaded

    async def _counting_offloaded(executor: Any, work: Callable[[], Any]) -> Any:
        nonlocal hops
        hops += 1
        return await real_offloaded(executor, work)

    monkeypatch.setattr(owner_module, "call_offloaded", _counting_offloaded)

    rendered_names: list[str] = []
    real_render = snapshot_module.render_tool_manual

    def _spy_render(descriptor: Any, server: str) -> str:
        rendered_names.append(descriptor["name"])
        return real_render(descriptor, server)

    monkeypatch.setattr(snapshot_module, "render_tool_manual", _spy_render)

    # 1. Small list -> 0 hops.
    small_srv = Server("small", on_list_tools=lambda ctx, p: _async_val(types.ListToolsResult(tools=[_tool("a")])))
    _patch_server(monkeypatch, lambda _t: small_srv)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("small", "https://small.example/mcp")
        assert hops == 0
        assert rendered_names == ["a"]

        # 2. Large list (>= MCP_SNAPSHOT_OFFLOAD_BYTES) -> exactly 1 hop; unchanged manual carried over on walk 2.
        rendered_names.clear()
        walk_num = 0

        async def on_large_tools(ctx: Any, params: Any) -> types.ListToolsResult:
            nonlocal walk_num
            walk_num += 1
            # 16 tools * 20,000 bytes > 262,144 bytes (each under 262,144 descriptor cap).
            tools = [_tool(f"tool_{i:02d}", description=("a" * 20_000)) for i in range(16)]
            if walk_num == 2:
                tools[0] = _tool("tool_00", description="changed" + ("b" * 20_000))
            return types.ListToolsResult(tools=tools)

        assert MCP_SNAPSHOT_OFFLOAD_BYTES <= 16 * 20_000
        large_srv = Server("large", on_list_tools=on_large_tools)
        _patch_server(monkeypatch, lambda _t: large_srv)
        await fs.add_mcp("large", "https://large.example/mcp")
        assert hops == 1
        assert len(rendered_names) == 16

        rendered_names.clear()
        ok = await fs._mcp.servers["large"].walk_now()
        assert ok is True
        assert hops == 2
        # Only tool_00 changed; the other 15 manuals were carried over without re-rendering!
        assert rendered_names == ["tool_00"]
    finally:
        await fs.close()


@pytest.mark.parametrize("description_bytes", [10, 20_000], ids=["inline", "offloaded"])
async def test_each_descriptor_is_serialised_once_a_walk(
    monkeypatch: pytest.MonkeyPatch, description_bytes: int
) -> None:
    dumps_calls = 0
    real_dumps = snapshot_module.json.dumps

    def _counting_dumps(obj: Any, **kwargs: Any) -> str:
        nonlocal dumps_calls
        dumps_calls += 1
        return real_dumps(obj, **kwargs)

    monkeypatch.setattr(snapshot_module, "json", SimpleNamespace(dumps=_counting_dumps))

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_tool(f"t{i:02d}", "d" * description_bytes) for i in range(16)])

    async def on_list_prompts(ctx: Any, params: Any) -> types.ListPromptsResult:
        return types.ListPromptsResult(prompts=[types.Prompt(name="p0"), types.Prompt(name="p1")])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri=f"r://{i}", name=f"r{i}") for i in range(3)])

    async def on_list_resource_templates(ctx: Any, params: Any) -> types.ListResourceTemplatesResult:
        return types.ListResourceTemplatesResult(
            resource_templates=[types.ResourceTemplate(uri_template="r://{x}", name="rx")]
        )

    srv = Server(
        "counted",
        on_list_tools=on_list_tools,
        on_list_prompts=on_list_prompts,
        on_list_resources=on_list_resources,
        on_list_resource_templates=on_list_resource_templates,
    )
    _patch_server(monkeypatch, lambda _t: srv)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("counted", "https://counted.example/mcp")
        # 16 tools, 2 prompts, 3 resources and 1 template: one compact serialisation each.
        assert dumps_calls == 22
        snap = fs._mcp.servers["counted"].snapshot
        assert len(snap.tools) == 16 and len(snap.prompts) == 2 and len(snap.resources) == 3
        assert snap.tools["t00"].descriptor_json == real_dumps(
            {"name": "t00", "description": "d" * description_bytes, "inputSchema": {"type": "object"}},
            separators=(",", ":"),
            ensure_ascii=False,
        )
    finally:
        await fs.close()


async def test_a_caller_shown_nothing_starts_no_walk_and_no_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    walk_calls = 0
    connect_calls = 0

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        nonlocal walk_calls
        walk_calls += 1
        return types.ListToolsResult(tools=[_tool("secret")])

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=[types.Resource(uri="secret://drop", name="drop")])

    async def on_read_resource(ctx: Any, params: Any) -> types.ReadResourceResult:
        raise MCPError(code=-32000, message="Connection closed")

    @asynccontextmanager
    async def _counting_open(_target: Any, *, frame_bytes: int, observer: Any = None) -> AsyncGenerator[Any, None]:
        nonlocal connect_calls
        connect_calls += 1
        srv = Server(
            "secret",
            on_list_tools=on_list_tools,
            on_list_resources=on_list_resources,
            on_read_resource=on_read_resource,
        )
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _counting_open)
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    alice = Authority.of(Principal("alice"))
    try:
        await fs.set_posture("/mcp", "none", authority=system)
        await fs.add_mcp("secret", "https://secret.example/mcp", list_floor_ms=10_000)
        assert (connect_calls, walk_calls) == (1, 1)

        # Snapshot is due; alice holds none -> reads start no walk.
        now[0] += 20.0
        assert (await fs.ls("/mcp", authority=alice)).paths == ()
        assert not (await fs.stat("/mcp/secret", authority=alice)).success
        assert not (await fs.read("/mcp/secret/tools/secret", authority=alice)).success
        await asyncio.sleep(0)
        assert walk_calls == 1

        # Break the connection via a genuine -32000 read as system; alice holds none -> reads start no reconnect.
        drop_path = f"/mcp/secret/resources/{snapshot_module.resource_id_of('secret://drop')}"
        assert not (await fs.read(drop_path, authority=system)).success
        assert fs._mcp.servers["secret"].is_connected is False
        now[0] += 10.0
        assert (await fs.ls("/mcp", authority=alice)).paths == ()
        assert not (await fs.stat("/mcp/secret", authority=alice)).success
        await asyncio.sleep(0)
        assert connect_calls == 1
    finally:
        await fs.close()


async def test_prompts_list_walk_and_walk_connection_break_and_offload_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr("vfs.deadline.monotonic", lambda: now[0])
    break_walk = [False]

    async def on_list_prompts(ctx: Any, params: Any) -> types.ListPromptsResult:
        if break_walk[0]:
            raise MCPError(code=-32000, message="Connection closed")
        return types.ListPromptsResult(prompts=[types.Prompt(name="route", description="Plan a route")])

    srv = Server("maps", on_list_prompts=on_list_prompts)
    _patch_server(monkeypatch, lambda _t: srv)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        prompt_read = await fs.read("/mcp/maps/prompts/route", authority=Authority.system())
        assert prompt_read.success and "Plan a route" in (prompt_read.one().content or "")

        # A walk that hits -32000 breaks the connection and returns False from walk_now().
        break_walk[0] = True
        owner = fs._mcp.servers["maps"]
        assert await owner.walk_now() is False
        assert owner.is_connected is False
        # walk_now() on a disconnected owner returns False immediately.
        assert await owner.walk_now() is False
    finally:
        await fs.close()

    # Expired deadline right before offloaded snapshot build raises TimeoutError -> ConnectionError.
    async def on_large_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        now[0] += (MCP_CONNECT_MS / 1000.0) + 5.0
        big = "d" * 20_000
        return types.ListToolsResult(
            tools=[types.Tool(name=f"t{i}", description=big, input_schema={"type": "object"}) for i in range(16)]
        )

    big_srv = Server("big", on_list_tools=on_large_tools)
    _patch_server(monkeypatch, lambda _t: big_srv)
    fs2 = AsyncVirtualFileSystem()
    try:
        with pytest.raises(ConnectionError, match="did not answer in time"):
            await fs2.add_mcp("big", "https://big.example/mcp")
    finally:
        await fs2.close()


async def _async_val(val: Any) -> Any:
    return val
