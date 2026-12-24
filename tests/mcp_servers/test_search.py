"""A search ranks the manuals of the connected servers' tools from the snapshots it holds, and sends nothing."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.mcp_servers.test_directory import FakeOwner, _install_fake, _maps_snapshot
from tests.support.embedding_doubles import ScriptedProvider
from tests.support.mcp_http import RecordingServer, json_reply, ok
from tests.support.per_caller import CountingStore
from tests.support.scripted_embedder import Scripted
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.embedding import HashEmbeddingProvider
from vfs.manual_search import (
    EMBED_RETRY_LAST_S,
    MCP_EMBED_FLOOR_MS,
    IndexCell,
    ManualFacts,
    ServerBudget,
    manual_facts,
)
from vfs.mcp_servers import fanout as fanout_module
from vfs.mcp_servers import transport as transport_module
from vfs.rerank import fanout_depth
from vfs.results import ErrorKind, Ranking, Severity

if TYPE_CHECKING:
    import httpx2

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
        # The client opens its listening GET again on its own clock; only a request with a method is a call sent.
        sent = [seen for seen in server.seen if seen.rpc]
        for roots in (None, ["/mcp"], ["/mcp/mail"], ["/mcp/mail/tools"], ["/mcp/mail/tools/act"]):
            found = await fs.search("act", paths=roots, authority=SYSTEM)
            assert found.success, (roots, found.errors)
            assert "/mcp/mail/tools/act" in _paths(found), roots
        for roots in (["/mcp/mail/prompts"], ["/bin"]):
            assert "/mcp/mail/tools/act" not in _paths(await fs.search("act", paths=roots, authority=SYSTEM)), roots
        assert [seen for seen in server.seen if seen.rpc] == sent
        await fs.add_mcp("quiet", URL.replace("mail", "quiet"), embed=False)
        assert "quiet" not in fs._mcp_budgets
        with pytest.raises(TypeError, match="embed"):
            await fs.add_mcp("loud", URL.replace("mail", "loud"), embed=cast("Any", "yes"))
        await fs.remove_mcp("mail")
        assert "mail" not in fs._mcp_budgets
    finally:
        await fs.close()


async def test_a_server_connected_again_with_no_embedding_sends_none_after_a_removal_that_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _describes(words: str) -> Any:
        def _answer(request: httpx2.Request, body: Any) -> httpx2.Response:
            tools = [{"name": "act", "description": words, "inputSchema": {"type": "object"}}]
            return json_reply(request, ok(body["id"], {"tools": tools}))

        return _answer

    class _HoldsDeletes(RecordingServer):
        def __init__(self) -> None:
            super().__init__()
            self.leaving, self.release = asyncio.Event(), asyncio.Event()

        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.method == "DELETE":
                self.leaving.set()
                await self.release.wait()
            return await super().handle_async_request(request)

    for ended_by, close_timeout in (("its own bound", 0.05), ("its caller", 30.0)):
        server, embedder = _HoldsDeletes(), Scripted()
        monkeypatch.setattr(transport_module, "build_http_transport", lambda server=server: server)
        fs = AsyncVirtualFileSystem(tool_embedder=embedder, close_timeout=close_timeout)
        try:
            await fs.add_mcp("mail", URL)
            removing = asyncio.create_task(fs.remove_mcp("mail"))
            await server.leaving.wait()
            if ended_by == "its caller":
                removing.cancel()
            with pytest.raises((TimeoutError, asyncio.CancelledError)):
                await removing
            assert "mail" not in fs._mcp_budgets, ended_by
            server.release.set()
            while "mail" in fs._mcp.ending:
                await asyncio.sleep(0)
            server.override["tools/list"] = _describes("the second server's own words")
            await fs.add_mcp("mail", URL, embed=False)
            for _ in range(3):
                assert "/mcp/mail/tools/act" in _paths(await fs.search("act", paths=["/mcp"], authority=SYSTEM))
            assert not [text for text in embedder.documents if "second server" in text], ended_by
        finally:
            server.release.set()
            with contextlib.suppress(TimeoutError):
                await fs.close()


async def test_a_peers_manual_is_bounded_in_what_is_embedded(caplog: pytest.LogCaptureFixture) -> None:
    now = [0.0]
    budget = ServerBudget("maps", HashEmbeddingProvider(8), limit=2, clock=lambda: now[0])
    secret = "a manual the peer wrote"
    tools = [(f"tool{n}", manual_facts(f"{secret} {n}")) for n in range(3)]
    other = [*tools, ("tool3", manual_facts(f"{secret} 3"))]
    ann_walk, ben_walk = IndexCell(), IndexCell()
    with caplog.at_level(logging.WARNING, logger="vfs.manual_search"):
        first = budget.pending(tools, ann_walk)
        assert len(first) == 2
        budget.vectors.want(lambda: first)
        await budget.vectors.settled()
        assert len(budget.vectors) == 2
        for _turn in range(2):
            assert budget.pending(tools, ann_walk) == {}
            assert budget.pending(other, ben_walk) == {}
    assert [record.getMessage() for record in caplog.records] == [
        "1 tool manuals of the server maps were not embedded; they are ranked by words",
        "2 tool manuals of the server maps were not embedded; they are ranked by words",
    ]
    assert all(secret not in record.getMessage() for record in caplog.records)
    budget.vectors.keep({tools[1][1].key})
    # A vector dropped with its snapshot gives nothing of the hour back.
    changed = [("tool0", manual_facts(f"{secret} again")), tools[1], tools[2]]
    assert budget.pending(changed, IndexCell()) == {}
    now[0] = MCP_EMBED_FLOOR_MS / 1000.0
    assert list(budget.pending(changed, IndexCell())) == [changed[0][1].key]


async def test_a_server_that_renames_its_tools_at_each_walk_is_sent_the_hours_texts_and_no_more() -> None:
    """Mutant: keep the floor by the tool's name alone, or keep every name a server ever gave."""
    now = [0.0]
    provider = Scripted()
    budget = ServerBudget("maps", provider, limit=50, clock=lambda: now[0])
    floor = MCP_EMBED_FLOOR_MS / 1000.0

    async def walk(turn: int) -> None:
        tools = [(f"walk{turn}_{n}", manual_facts(f"walk {turn} tool {n}")) for n in range(20)]
        budget.vectors.keep({facts.key for _name, facts in tools})
        budget.vectors.want(lambda: budget.pending(tools, IndexCell()))
        await budget.vectors.settled()

    for turn in range(6):
        now[0] = turn * 60.0
        await walk(turn)
    assert len(provider.documents) == 50
    # The first walk's 20 texts are an hour old, and the later walks' 30 are not.
    now[0] = floor
    await walk(6)
    assert len(provider.documents) == 70
    await walk(7)
    assert len(provider.documents) == 70
    assert len(budget._embedded_at) == 50


async def test_a_tool_whose_text_changed_waits_its_own_hour_where_the_servers_has_room() -> None:
    now = [0.0]
    budget = ServerBudget("maps", HashEmbeddingProvider(8), limit=9, clock=lambda: now[0])
    first = [("tool0", manual_facts("before"))]
    budget.vectors.want(lambda: budget.pending(first, IndexCell()))
    await budget.vectors.settled()
    changed = [("tool0", manual_facts("after")), ("tool1", manual_facts("new"))]
    assert list(budget.pending(changed, IndexCell())) == [changed[1][1].key]
    now[0] = MCP_EMBED_FLOOR_MS / 1000.0
    assert list(budget.pending(changed, IndexCell())) == [facts.key for _name, facts in changed]


async def test_a_text_the_embedder_refuses_counts_as_one_sent_and_a_failed_request_as_none() -> None:
    """Mutant: count what is held alone, which lets a server's refused texts be sent at every search."""
    now = [0.0]
    provider = ScriptedProvider(token_of=len, real_input_tokens=50)
    budget = ServerBudget("maps", provider, limit=2, clock=lambda: now[0])
    refused, changed = manual_facts("the peer's words " * 8), manual_facts("the peer's other words " * 8)
    tools = [("tool0", refused), ("tool1", manual_facts("short")), ("tool2", manual_facts("late"))]

    async def search(asked: list[tuple[str, ManualFacts]]) -> int:
        """Search once more at this instant, and answer how many requests it made."""
        before = len(provider.calls)
        budget.vectors.want(lambda: budget.pending(asked, IndexCell()))
        await budget.vectors.settled()
        return len(provider.calls) - before

    # The two of them, the refused one alone, the fixed text, and the other.
    assert await search(tools) == 4
    assert len(budget.vectors) == 1
    for turn in range(1, 60):
        now[0] = turn * 60.0
        assert await search([*tools, ("tool0", changed)]) == 0
    # A request that failed whole embedded nothing: the texts are sent again after the provider's wait.
    failing = ScriptedProvider(failures=[OSError(), OSError()])
    lost = ServerBudget("maps", failing, limit=2, clock=lambda: now[0])
    for turn in range(3):
        now[0] += EMBED_RETRY_LAST_S
        walked = [("tool0", manual_facts(f"text {turn}"))]
        lost.vectors.want(lambda walked=walked: lost.pending(walked, IndexCell()))
        await lost.vectors.settled()
    assert (len(failing.calls), len(lost.vectors), lost._sent) == (3, 1, {})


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
        # The client opens its listening GET again on its own clock; only a request with a method is a call sent.
        sent = [seen for seen in server.seen if seen.rpc]
        asked = len(store.asked)
        own = await fs.search("act", globs_not=NO_FILES, authority=ANN)
        assert "/mcp/mail/tools/act" in _paths(own)
        other = await fs.search("act", globs_not=NO_FILES, authority=BEN)
        assert "/mcp/mail/tools/act" not in _paths(other)
        at_server = await fs.search("act", paths=["/mcp/mail"], authority=BEN)
        assert [error.kind for error in at_server.errors] == [ErrorKind.truncated]
        assert ([seen for seen in server.seen if seen.rpc], len(store.asked)) == (sent, asked)
    finally:
        await fs.close()


async def test_an_anonymous_caller_is_shown_a_servers_tools_by_its_directories() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    _install_fake(fs, FakeOwner(_maps_snapshot()))
    anonymous = Authority.anonymous()
    try:
        assert "/mcp/maps/tools/geocode" in _paths(await fs.search("coordinates", authority=anonymous))
        assert (await fs.set_posture("/mcp/maps/tools", "list", authority=SYSTEM)).success
        assert (await fs.set_posture("/mcp/maps/tools/geocode", "read", authority=SYSTEM)).success
        assert (await fs.read("/mcp/maps/tools/geocode", authority=anonymous)).success
        hidden = await fs.search("coordinates", authority=anonymous)
        assert "/mcp/maps/tools/geocode" not in _paths(hidden)
        assert "/mcp/maps/tools/geocode" not in _paths(
            await fs.search("coordinates", paths=["/mcp"], authority=anonymous)
        )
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


async def test_a_failed_rights_question_is_the_heads_failure_at_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, tool_vectors=False)
    assert (await fs.write(path="/coordinates.md", content="coordinates of a place")).success
    _install_fake(fs, FakeOwner(_maps_snapshot()))

    async def broken(**_kwargs: Any) -> Any:
        raise RuntimeError("the grants table is gone")

    monkeypatch.setattr(storage, "rungs_at", broken)
    try:
        for roots in (["/mcp"], ["/mcp/maps"], ["/mcp/maps/tools/geocode"]):
            scoped = await fs.search("coordinates", paths=roots, authority=ANN)
            assert scoped.success is False, roots
            assert [(error.kind, error.severity) for error in scoped.errors] == [
                (ErrorKind.unavailable, Severity.error)
            ], roots
        unscoped = await fs.search("coordinates", authority=ANN)
        assert unscoped.success is True
        assert _paths(unscoped) == ["/coordinates.md"]
        # The one head of tools, /mcp's, asks the rights of a named caller, and its failure is a warning.
        assert [(error.kind, error.severity) for error in unscoped.errors] == [
            (ErrorKind.unavailable, Severity.warning)
        ]
    finally:
        await fs.close()


async def test_the_storage_is_asked_deeper_only_where_a_server_may_answer_too(monkeypatch: pytest.MonkeyPatch) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, tool_vectors=False)
    assert (await fs.write(path="/docs/a.md", content="coordinates", parents=True, authority=SYSTEM)).success
    asked: list[int] = []
    real = storage.search

    async def search(**kwargs: Any) -> Any:
        asked.append(kwargs["limit"])
        return await real(**kwargs)

    monkeypatch.setattr(storage, "search", search)
    try:
        for roots in (None, ["/"], ["/docs"]):
            assert _paths(await fs.search("coordinates", paths=roots, limit=10, authority=SYSTEM)) == ["/docs/a.md"]
        assert asked == [10, 10, 10]
        asked.clear()
        _install_fake(fs, FakeOwner(_maps_snapshot()))
        for roots in (None, ["/"], ["/docs"]):
            assert "/docs/a.md" in _paths(await fs.search("coordinates", paths=roots, limit=10, authority=SYSTEM))
        assert asked == [fanout_depth(10), fanout_depth(10), 10]
    finally:
        await fs.close()


async def test_a_search_that_ranks_no_tool_of_a_server_starts_no_walk() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    owner = FakeOwner(_maps_snapshot())
    _install_fake(fs, owner)
    try:
        assert (await fs.set_posture("/mcp/maps", "none", authority=SYSTEM)).success
        hidden = await fs.search("coordinates", authority=Authority.anonymous())
        assert "/mcp/maps/tools/geocode" not in _paths(hidden)
        missed = await fs.search("zzzz", paths=["/mcp"], authority=SYSTEM)
        assert missed.rows == ()
        assert owner.refresh_calls == 0
        await fs.search("coordinates", paths=["/mcp"], authority=SYSTEM)
        assert owner.refresh_calls == 1
    finally:
        await fs.close()


def _tools_by_caller(server: RecordingServer) -> None:
    """Have *server* list, for each caller's token, ``act`` described for that caller, ``share``, and two of its own."""

    def _tools(request: httpx2.Request, body: Any) -> httpx2.Response:
        token = request.headers.get("authorization", "Bearer none").removeprefix("Bearer ")
        actor = token.split("-")[1] if token.startswith("tok-") else "none"
        host = request.url.host
        described = [
            ("act", f"Act for {actor} at {host}."),
            ("share", f"Share a note at {host}."),
            (f"{actor}1", f"First of {actor} at {host}."),
            (f"{actor}2", f"Second of {actor} at {host}."),
        ]
        tools = [{"name": name, "description": text, "inputSchema": {"type": "object"}} for name, text in described]
        return json_reply(request, ok(body.get("id"), {"tools": tools}))

    server.override["tools/list"] = _tools


async def test_a_per_caller_servers_vectors_are_bounded_across_its_callers(monkeypatch: pytest.MonkeyPatch) -> None:
    server = _recording(monkeypatch)
    _tools_by_caller(server)
    provider = Scripted()
    fs = AsyncVirtualFileSystem(tool_embedder=provider)
    try:
        await fs.add_mcp("mail", URL, credentials=CountingStore())
        await fs.add_mcp("quiet", URL.replace("mail", "quiet"), credentials=CountingStore(), embed=False)
        budget = fs._mcp_budgets["mail"]
        monkeypatch.setattr(budget, "_limit", 5)
        for name in ("mail", "quiet"):
            await fs.grant(f"/mcp/{name}", "anyone", "contribute", authority=SYSTEM)
        for who in (ANN, BEN):
            for name in ("mail", "quiet"):
                assert (await fs.exec(f"/mcp/{name}/tools/act", authority=who)).success
        await fs.search("act", paths=["/mcp"], authority=ANN)
        await budget.vectors.settled()
        assert len(budget.vectors) == 4
        await fs.search("act", paths=["/mcp"], authority=BEN)
        await budget.vectors.settled()
        assert len(budget.vectors) == 5
        await fs.search("act", paths=["/mcp"], authority=ANN)
        await budget.vectors.settled()
        assert len(budget.vectors) == 5
        sent = provider.documents
        assert len(sent) == 5
        assert sum("Act for" in text for text in sent) == 1
        assert sum("Share a note" in text for text in sent) == 1
        assert not [text for text in sent if "quiet.example" in text]
    finally:
        await fs.close()
