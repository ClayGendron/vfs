"""A search ranks the manuals of the connected servers' tools from the snapshots it holds, and sends nothing."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.mcp_servers.test_directory import FakeOwner, _install_fake, _maps_snapshot
from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.manual_search import MCP_EMBED_FLOOR_MS, ServerBudget, manual_facts
from vfs.mcp_servers import fanout as fanout_module
from vfs.mcp_servers import transport as transport_module
from vfs.results import ErrorKind, Ranking, Severity

if TYPE_CHECKING:
    from vfs.paths import Path

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
URL = "https://mail.example/mcp"
NO_FILES = ("/*.md",)


def _paths(result: Ranking) -> list[str]:
    return [str(path) for path in result.paths]


def _recording(monkeypatch: pytest.MonkeyPatch) -> RecordingServer:
    server = RecordingServer()
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    return server


async def test_a_servers_tool_is_ranked_from_the_snapshot_and_nothing_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    server = _recording(monkeypatch)
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("mail", URL)
        assert "mail" in fs._mcp_budgets
        sent = len(server.seen)
        for roots in (None, ["/mcp"], ["/mcp/mail"], ["/mcp/mail/tools"], ["/mcp/mail/tools/act"]):
            found = await fs.search("act", paths=roots, authority=SYSTEM)
            assert found.success, (roots, found.errors)
            assert "/mcp/mail/tools/act" in _paths(found), roots
        for roots in (["/mcp/mail/prompts"], ["/bin"]):
            assert "/mcp/mail/tools/act" not in _paths(await fs.search("act", paths=roots, authority=SYSTEM)), roots
        assert len(server.seen) == sent
        await fs.add_mcp("quiet", URL.replace("mail", "quiet"), embed=False)
        assert "quiet" not in fs._mcp_budgets
        with pytest.raises(TypeError, match="embed"):
            await fs.add_mcp("loud", URL.replace("mail", "loud"), embed=cast("Any", "yes"))
        await fs.remove_mcp("mail")
        assert "mail" not in fs._mcp_budgets
    finally:
        await fs.close()


async def test_a_peers_manual_is_bounded_in_what_is_embedded(caplog: pytest.LogCaptureFixture) -> None:
    now = [0.0]
    budget = ServerBudget("maps", HashEmbeddingProvider(8), limit=2, clock=lambda: now[0])
    secret = "a manual the peer wrote"
    tools = [(f"tool{n}", manual_facts(f"{secret} {n}")) for n in range(3)]
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        first = budget.pending(tools)
        assert len(first) == 2
        budget.vectors.want(lambda: first)
        await budget.vectors.settled()
        assert len(budget.vectors) == 2
        assert budget.pending(tools) == {}
    assert [record.getMessage() for record in caplog.records] == [
        "1 tool manuals of the server maps were not embedded; they are ranked by words"
    ]
    assert all(secret not in record.getMessage() for record in caplog.records)
    budget.vectors.keep({tools[1][1].key})
    changed = [("tool0", manual_facts(f"{secret} again")), tools[1], tools[2]]
    assert list(budget.pending(changed)) == [tools[2][1].key]
    now[0] = MCP_EMBED_FLOOR_MS / 1000.0
    assert list(budget.pending(changed)) == [changed[0][1].key]


async def test_a_search_starts_a_due_walk_and_does_not_wait() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    owner = FakeOwner(_maps_snapshot())
    _install_fake(fs, owner)
    try:
        found = await fs.search("coordinates", authority=SYSTEM)
        assert "/mcp/maps/tools/geocode" in _paths(found)
        assert owner.refresh_calls == 1
        assert not [error for error in found.errors if error.path == "/mcp/maps"]
    finally:
        await fs.close()


async def test_a_hit_of_a_server_that_is_down_carries_the_warning() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    _install_fake(fs, FakeOwner(_maps_snapshot(), connected=False))
    try:
        hit = await fs.search("coordinates", paths=["/mcp"], authority=SYSTEM)
        assert _paths(hit) == ["/mcp/maps/tools/geocode"]
        stale = [(error.kind, error.severity, error.path) for error in hit.errors]
        assert stale == [(ErrorKind.backend_unavailable, Severity.warning, cast("Path", "/mcp/maps"))]
        missed = await fs.search("zzzz", paths=["/mcp"], authority=SYSTEM)
        assert (missed.rows, missed.errors) == ((), [])
    finally:
        await fs.close()


async def test_a_per_caller_server_is_ranked_from_the_callers_own_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    server = _recording(monkeypatch)
    store = CountingStore()
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("mail", URL, credentials=store)
        await fs.grant("/mcp/mail", "anyone", "contribute", authority=SYSTEM)
        before = await fs.search("act", globs_not=NO_FILES, authority=ANN)
        assert "/mcp/mail/tools/act" not in _paths(before)
        assert (store.asked, server.seen) == ([], [])
        assert (await fs.exec("/mcp/mail/tools/act", authority=ANN)).success
        sent = len(server.seen)
        asked = len(store.asked)
        own = await fs.search("act", globs_not=NO_FILES, authority=ANN)
        assert "/mcp/mail/tools/act" in _paths(own)
        other = await fs.search("act", globs_not=NO_FILES, authority=BEN)
        assert "/mcp/mail/tools/act" not in _paths(other)
        at_server = await fs.search("act", paths=["/mcp/mail"], authority=BEN)
        assert [error.kind for error in at_server.errors] == [ErrorKind.truncated]
        assert (len(server.seen), len(store.asked)) == (sent, asked)
    finally:
        await fs.close()


async def test_an_anonymous_caller_is_shown_a_servers_tools_by_its_directories() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    _install_fake(fs, FakeOwner(_maps_snapshot()))
    anonymous = Authority.anonymous()
    try:
        assert "/mcp/maps/tools/geocode" in _paths(await fs.search("coordinates", authority=anonymous))
        assert (await fs.set_posture("/mcp/maps/tools", "list", authority=SYSTEM)).success
        assert (await fs.grant("/mcp/maps/tools/geocode", "anyone", "read", authority=SYSTEM)).success
        hidden = await fs.search("coordinates", authority=anonymous)
        assert "/mcp/maps/tools/geocode" not in _paths(hidden)
        assert "/mcp/maps/tools/geocode" in _paths(await fs.search("coordinates", authority=SYSTEM))
    finally:
        await fs.close()


async def test_a_wall_while_a_servers_tools_are_judged_is_one_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    _install_fake(fs, FakeOwner(_maps_snapshot()))
    monkeypatch.setattr(fanout_module.vfs_deadline, "WALL_TIME_BUDGET", 0.0)
    try:
        found = await fs.search("coordinates", paths=["/mcp"], globs=("/mcp/maps/**",), authority=SYSTEM)
        assert [(error.kind, error.severity) for error in found.errors] == [(ErrorKind.truncated, Severity.warning)]
    finally:
        await fs.close()


async def test_a_server_connected_without_vectors_is_ranked_beside_one_with_them() -> None:
    fs = AsyncVirtualFileSystem()
    _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
    _install_fake(fs, FakeOwner(_maps_snapshot("roads")))
    vectors = fs._tool_vectors
    assert vectors is not None
    budget = ServerBudget("maps", vectors.provider)
    fs._mcp_budgets["maps"] = budget
    try:
        await fs.search("coordinates", paths=["/mcp"], authority=SYSTEM)
        await budget.vectors.settled()
        found = await fs.search("coordinates for a place", paths=["/mcp"], authority=SYSTEM)
        assert {"/mcp/maps/tools/geocode", "/mcp/roads/tools/geocode"} <= set(_paths(found))
        assert found.legs is not None and found.legs["vector"]["hits"] is not None
    finally:
        await fs.close()
