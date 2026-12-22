"""What each caller of a server that acts as its caller is shown, and what its first read waits for."""

from __future__ import annotations

import asyncio
from typing import Any, cast

import pytest

from tests.mcp_servers.test_directory import FakeOwner, _install_fake, _maps_snapshot
from tests.support.mcp_http import RecordingServer, status
from tests.support.per_caller import CountingStore, HeldServer, list_by_caller, token_for
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.credentials import inbound_token
from vfs.deadline import Deadline
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.directory import ABOVE_DETAIL, SEARCH_DETAIL, unopened_servers
from vfs.mcp_servers.registry import CallerOwner, CallerServers
from vfs.results import ErrorKind, Severity

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
URL = "https://mail.example/mcp"


async def _mail(
    monkeypatch: pytest.MonkeyPatch, server: RecordingServer | None = None
) -> tuple[AsyncVirtualFileSystem, RecordingServer, CountingStore]:
    server = RecordingServer() if server is None else server
    list_by_caller(server)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    store = CountingStore()
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store)
    return fs, server, store


async def test_each_caller_is_shown_its_own_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, _store = await _mail(monkeypatch)
    try:
        ann = await fs.ls("/mcp/mail/tools", authority=ANN)
        ben = await fs.ls("/mcp/mail/tools", authority=BEN)
        assert [str(row.path) for row in ann.rows] == ["/mcp/mail/tools/t-ann"]
        assert [str(row.path) for row in ben.rows] == ["/mcp/mail/tools/t-ben"]
        assert (await fs.exec("/mcp/mail/tools/t-ann", authority=ANN)).success
        refused = await fs.exec("/mcp/mail/tools/t-ann", authority=BEN)
        assert not refused.success, "Ben is not shown Ann's tool"
        assert len(server.rpc_seen("initialize")) == 2
        callable_by_ann = await fs._callable_tools(ANN)
        assert [str(p) for p in callable_by_ann if str(p).startswith("/mcp/")] == ["/mcp/mail/tools/t-ann"]
    finally:
        await fs.close()


async def test_a_first_read_waits_for_its_open_and_a_later_one_waits_for_no_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, server, _store = await _mail(monkeypatch)
    try:
        first = await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)
        assert first.success, first.errors
        assert len(server.rpc_seen("initialize")) == 1

        owner = fs._mcp.pools["mail"].live_owner(ANN)
        assert owner is not None
        held = asyncio.Event()

        async def _held_walk(*_args: object, **_kwargs: object) -> object:
            await held.wait()
            raise RuntimeError

        monkeypatch.setattr(owner, "_walk_client", _held_walk)
        walking = asyncio.create_task(owner.walk_now())
        await asyncio.sleep(0)
        assert owner.is_walking
        later = await fs.ls("/mcp/mail/tools", authority=ANN)
        assert [str(row.path) for row in later.rows] == ["/mcp/mail/tools/t-ann"]
        held.set()
        await walking
    finally:
        await fs.close()


async def test_a_listing_from_above_opens_nothing_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/mail", "ann", "list", authority=SYSTEM)
        listed = await fs.ls("/mcp", authority=ANN)
        assert [str(row.path) for row in listed.rows] == ["/mcp/mail"] and listed.errors == []
        tree = await fs.tree("/mcp", authority=ANN)
        assert [str(row.path) for row in tree.rows] == [
            "/mcp/mail",
            "/mcp/mail/prompts",
            "/mcp/mail/resources",
            "/mcp/mail/tools",
        ]
        shallow = await fs.tree("/mcp", max_depth=2, authority=ANN)
        assert len(shallow.rows) == 4 and shallow.errors == []
        globbed = await fs.glob("**", paths=["/mcp"], authority=ANN)
        assert "/mcp/mail/tools" in [str(row.path) for row in globbed.rows]
        grepped = await fs.grep("t-", paths=["/mcp"], authority=ANN)
        for answered in (tree, globbed, grepped):
            assert [(e.kind, e.severity, str(e.path)) for e in answered.errors] == [
                (ErrorKind.truncated, Severity.warning, "/mcp/mail")
            ]
            assert answered.errors[0].message.endswith(ABOVE_DETAIL)
        for who in (BEN, Authority.anonymous()):
            for hidden in (await fs.tree("/mcp", authority=who), await fs.glob("**", paths=["/mcp"], authority=who)):
                assert not any(str(row.path).startswith("/mcp/mail") for row in hidden.rows)
                assert not any(e.kind is ErrorKind.truncated for e in hidden.errors)
        assert await fs._callable_tools(ANN) == ()
        assert store.asked == [] and server.seen == []

        assert (await fs.ls("/mcp/mail/tools", authority=ANN)).success
        opened = await fs.tree("/mcp", authority=ANN)
        assert "/mcp/mail/tools/t-ann" in [str(row.path) for row in opened.rows] and opened.errors == []
    finally:
        await fs.close()


async def test_a_listing_from_above_in_a_line(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        statuses = {}
        for line in ("ls /mcp", "glob '**' /mcp", "grep -r t- /mcp", "find /mcp"):
            run = await fs.cli(line, authority=ANN)
            statuses[line.split()[0]] = run.exit_code
        assert statuses == {"ls": 0, "glob": 2, "grep": 2, "find": 1}
        assert store.asked == [] and server.seen == []
    finally:
        await fs.close()


async def test_a_first_read_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    held_server = HeldServer()
    held_server.release.set()
    fs, server, store = await _mail(monkeypatch, held_server)
    try:
        store.hold = asyncio.Event()
        held = await fs.cli("ls /mcp/mail/tools", limits={"deadline_ms": 150}, authority=ANN)
        assert held.exit_code == 124
        assert server.seen == []
        store.hold = None

        pool = fs._mcp.pools["mail"]
        monkeypatch.setattr(pool, "_size", 1)
        assert (await fs.ls("/mcp/mail/tools", authority=BEN)).success
        with fs._mcp.view(BEN) as servers:
            assert "mail" in servers, "Ben's connection is in use for the block"
            room = await fs.cli("ls /mcp/mail/tools", limits={"deadline_ms": 150}, authority=ANN)
        assert room.exit_code == 124
        monkeypatch.setattr(pool, "_size", 8)

        held_server.release.clear()
        carol = Authority.of(Principal("carol"))
        first = asyncio.create_task(fs.ls("/mcp/mail/tools", authority=carol))
        await asyncio.sleep(0.05)
        joined = await fs.cli("ls /mcp/mail/tools", limits={"deadline_ms": 150}, authority=carol)
        assert joined.exit_code == 124
        assert len(server.rpc_seen("initialize")) == 1 or not first.done()
        held_server.release.set()
        assert (await first).success
    finally:
        held_server.release.set()
        await fs.close()


async def test_a_callers_connection_reads_as_its_owner_and_asks_before_it_sends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        assert (await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)).success
        with fs._mcp.view(ANN) as servers:
            assert list(servers) == ["mail"] and len(servers) == 1
            caller = servers["mail"]
            assert isinstance(caller, CallerOwner)
            assert caller.name == "mail" and caller.is_connected and not caller.last_walk_failed
            asked = len(store.asked)
            store.none_for = {"ann"}
            refused = await caller.call_tool(
                tool_name="t-ann",
                expected_digest="",
                arguments={},
                deadline=Deadline.after(1.0),
                commit_claim=_no_claim,
            )
            assert refused.error_kind == ErrorKind.permission_denied and not refused.claim_committed
            assert len(store.asked) == asked + 1 and server.rpc_seen("tools/call") == []
            caller.signal_stop()
            await caller.stop(timeout=1.0)
    finally:
        await fs.close()


async def _no_claim(_deadline: Deadline) -> None:
    return None


async def test_a_piped_line_opens_and_gathers_where_it_cannot_learn(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        await fs.grant("/mcp/mail", "anyone", "contribute", authority=SYSTEM)
        assert await fs.exec_takes_input("/mcp/mail/tools/t-ann", authority=ANN) is False
        assert len(server.rpc_seen("initialize")) == 1, "the line's question opened the caller's connection"
        store.none_for = {"ben"}
        assert await fs.exec_takes_input("/mcp/mail/tools/t-ben", authority=BEN) is True
        refused = await fs.exec("/mcp/mail/tools/t-ben", stdin=b"gathered", authority=BEN)
        assert refused.errors[0].kind == ErrorKind.permission_denied
        assert server.rpc_seen("tools/call") == []
    finally:
        await fs.close()


async def test_a_search_opens_nothing_at_any_root(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/mail", "ann", "list", authority=SYSTEM)
        above = await fs.search("mail", paths=["/mcp"], authority=ANN)
        assert [(e.kind, e.severity, str(e.path)) for e in above.errors] == [
            (ErrorKind.truncated, Severity.warning, "/mcp/mail")
        ]
        assert above.errors[0].message.endswith(ABOVE_DETAIL)
        for root in ("/mcp/mail", "/mcp/mail/tools", "/mcp/mail/tools/t-ann"):
            beneath = await fs.search("mail", paths=[root], authority=ANN)
            assert [(e.kind, str(e.path)) for e in beneath.errors] == [(ErrorKind.truncated, "/mcp/mail")], root
            assert beneath.errors[0].message.endswith(SEARCH_DETAIL)
        both = await fs.search("mail", paths=["/mcp/mail/tools", "/mcp/mail/prompts"], authority=ANN)
        assert len(both.errors) == 1, "one record for each server"
        hidden = await fs.search("mail", paths=["/mcp/mail/tools"], authority=BEN)
        unconnected = await fs.search("mail", paths=["/mcp/nowhere/tools"], authority=BEN)
        assert [e.kind for e in hidden.errors] == [e.kind for e in unconnected.errors]
        assert not any(e.kind is ErrorKind.truncated for e in hidden.errors)
        assert not any(e.kind is ErrorKind.truncated for e in (await fs.search("mail", authority=ANN)).errors)
        assert store.asked == [] and server.seen == []

        assert (await fs.ls("/mcp/mail/tools", authority=ANN)).success
        live = await fs.search("mail", paths=["/mcp/mail/tools"], authority=ANN)
        assert live.errors == []
        gone = await fs.search("mail", paths=["/mcp/mail/tools/t-ben"], authority=ANN)
        assert [e.kind for e in gone.errors] == [ErrorKind.not_found]
    finally:
        await fs.close()


async def test_every_reader_is_handed_the_callers_snapshot_or_none(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _server, _store = await _mail(monkeypatch)
    try:
        assert (await fs.ls("/mcp/mail/tools", authority=BEN)).success
        bens = fs._mcp.pools["mail"].live_owner(BEN)
        assert bens is not None
        read_by: list[object] = []
        real = vars(owner_module.ServerOwner)["snapshot"]

        def _spied(owner: owner_module.ServerOwner) -> object:
            read_by.append(owner)
            return real.__get__(owner, owner_module.ServerOwner)

        monkeypatch.setattr(owner_module.ServerOwner, "snapshot", property(_spied))
        answers = [
            await fs.ls("/mcp", authority=ANN),
            await fs.tree("/mcp", authority=ANN),
            await fs.glob("**", paths=["/mcp"], authority=ANN),
            await fs.grep("t-", paths=["/mcp"], authority=ANN),
            await fs.search("t-", paths=["/mcp"], authority=ANN),
        ]
        for answered in answers:
            assert not any("t-ben" in str(row) for row in getattr(answered, "rows", ())), answered
        assert await fs._callable_tools(ANN) == ()
        assert bens not in read_by
        batched = await fs.stat(paths=["/mcp/mail/tools/t-ben", "/mcp/mail/tools/t-ann"], authority=ANN)
        assert [str(row.path) for row in batched.rows] == ["/mcp/mail/tools/t-ann"]
        assert await fs.exec_takes_input("/mcp/mail/tools/t-ann", authority=ANN) is False
        assert bens not in read_by, "Ann's batch and her line opened her own connection and read only it"
    finally:
        await fs.close()


async def test_a_glob_or_grep_beneath_the_server_opens_as_a_first_read(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        globbed = await fs.glob("**", paths=["/mcp/mail/tools"], authority=ANN)
        assert [str(row.path) for row in globbed.rows] == ["/mcp/mail/tools", "/mcp/mail/tools/t-ann"]
        assert len(server.rpc_seen("initialize")) == 1 and len(store.asked) == 1
        grepped = await fs.grep("t-ben", paths=["/mcp/mail", "/mcp/mail/tools"], authority=BEN)
        assert grepped.success and len(server.rpc_seen("initialize")) == 2, "one open for the two roots"

        store.none_for = {"carol"}
        carol = Authority.of(Principal("carol"))
        refused = await fs.glob("**", paths=["/mcp/mail/tools", "/mcp/mail/prompts"], authority=carol)
        assert [(e.kind, str(e.path)) for e in refused.errors] == [
            (ErrorKind.permission_denied, "/mcp/mail/tools"),
            (ErrorKind.permission_denied, "/mcp/mail/prompts"),
        ]
        assert len([r for r in store.asked if r.authority == carol]) == 1, "a refused open is asked once"
        mixed = await fs.glob("**", paths=["/mcp/mail/tools", "/mcp"], authority=carol)
        assert [e.kind for e in mixed.errors] == [ErrorKind.permission_denied, ErrorKind.truncated]

        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        dave = Authority.of(Principal("dave"))
        hidden = await fs.glob("**", paths=["/mcp/mail/tools"], authority=dave)
        unconnected = await fs.glob("**", paths=["/mcp/nowhere/tools"], authority=dave)
        assert [e.kind for e in hidden.errors] == [e.kind for e in unconnected.errors]
        assert not [r for r in store.asked if r.authority == dave]
        assert unopened_servers({}) == []
    finally:
        await fs.close()


async def _two_servers(
    monkeypatch: pytest.MonkeyPatch, server: RecordingServer
) -> tuple[AsyncVirtualFileSystem, CountingStore, CountingStore]:
    list_by_caller(server)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    mail, cal = CountingStore(), CountingStore()
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=mail)
    await fs.add_mcp("cal", "https://cal.example/mcp", credentials=cal)
    return fs, mail, cal


@pytest.mark.slow
async def test_a_batched_read_opens_each_per_caller_server_once(monkeypatch: pytest.MonkeyPatch) -> None:
    server = RecordingServer()
    fs, mail, cal = await _two_servers(monkeypatch, server)
    try:
        many = [f"/mcp/mail/tools/x{i}" for i in range(10_000)]
        batch = await fs.stat(paths=[*many, "/mcp/mail/tools/t-ann"], authority=ANN)
        assert [str(row.path) for row in batch.rows] == ["/mcp/mail/tools/t-ann"]
        assert len(server.rpc_seen("initialize")) == 1 and len(mail.asked) == 1

        order: list[str] = []
        real_open = CallerServers.open

        async def _spied(self: CallerServers, name: str, deadline: Deadline) -> object:
            order.append(name)
            return await real_open(self, name, deadline)

        monkeypatch.setattr(CallerServers, "open", _spied)
        both = await fs.stat(paths=["/mcp/mail/tools/t-ben", "/mcp/cal/tools/t-ben"], authority=BEN)
        assert order == ["cal", "mail"] and both.success
        assert [str(row.path) for row in both.rows] == ["/mcp/mail/tools/t-ben", "/mcp/cal/tools/t-ben"]

        cal.none_for = {"carol"}
        carol = Authority.of(Principal("carol"))
        mixed = await fs.stat(paths=["/mcp/cal/tools/t-carol", "/mcp/mail/tools/t-carol"], authority=carol)
        assert [(e.kind, str(e.path)) for e in mixed.errors] == [
            (ErrorKind.permission_denied, "/mcp/cal/tools/t-carol")
        ]
        assert [str(row.path) for row in mixed.rows] == ["/mcp/mail/tools/t-carol"]
    finally:
        await fs.close()


async def test_a_batched_read_past_its_deadline_opens_no_later_server(monkeypatch: pytest.MonkeyPatch) -> None:
    server = HeldServer()
    fs, _mail_store, _cal_store = await _two_servers(monkeypatch, server)
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 100)
    try:
        timed = await fs.stat(paths=["/mcp/mail/tools/t-ann", "/mcp/cal/tools/t-ann"], authority=ANN)
        assert [(e.kind, str(e.path)) for e in timed.errors] == [
            (ErrorKind.timeout, "/mcp/mail/tools/t-ann"),
            (ErrorKind.timeout, "/mcp/cal/tools/t-ann"),
        ]
        await asyncio.sleep(0.05)
        assert not any("mail.example" in seen.url for seen in server.seen), "the later server was not opened"
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        hidden = await fs.stat(paths=["/mcp/mail/tools/t-ben"], authority=BEN)
        unconnected = await fs.stat(paths=["/mcp/nowhere/tools/t-ben"], authority=BEN)
        assert [e.kind for e in hidden.errors] == [e.kind for e in unconnected.errors]
    finally:
        server.release.set()
        await fs.close()


async def test_a_path_beneath_a_hidden_server_answers_as_an_unconnected_name_past_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = HeldServer()
    fs, mail, _cal_store = await _two_servers(monkeypatch, server)
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 100)
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/cal", "ann", "read", authority=SYSTEM)

        async def _answers(name: str) -> list[list[tuple[str, str, str]]]:
            """What each broad read says of three paths, *name*'s among them, with *name* written as one word."""
            paths = [f"/mcp/{name}/tools/x", "/mcp/cal/tools/x", f"/mcp/{name}"]
            found = (
                await fs.stat(paths=paths, authority=ANN),
                await fs.read(paths=paths, authority=ANN),
                await fs.ls(paths=paths, authority=ANN),
                await fs.glob("**", paths=paths, authority=ANN),
                await fs.grep("x", paths=paths, authority=ANN),
            )
            return [[(e.kind, str(e.path).replace(name, "_"), e.message) for e in read.errors] for read in found]

        hidden = await _answers("mail")
        assert all((ErrorKind.timeout, "/mcp/cal/tools/x") in [(k, p) for k, p, _m in read] for read in hidden)
        assert hidden == await _answers("nowhere")
        assert mail.asked == []
    finally:
        server.release.set()
        await fs.close()


@pytest.mark.parametrize("verb", ["glob", "grep", "stat"])
async def test_a_hidden_server_costs_one_rights_question_more_than_an_unconnected_name(
    monkeypatch: pytest.MonkeyPatch, verb: str
) -> None:
    """However many roots a call names: a question a root would cost a slow read, and tell the two apart by time."""
    server = RecordingServer()
    list_by_caller(server)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    asked: list[int] = []
    real = storage.rungs_at

    async def _counted(**kwargs: Any) -> Any:
        asked.append(len(kwargs["paths"]))
        return await real(**kwargs)

    async def _questions(name: str, who: Authority, count: int) -> list[int]:
        roots = [f"/mcp/{name}/tools/x{i}" for i in range(count)]
        asked.clear()
        if verb == "glob":
            await fs.glob("**", paths=roots, authority=who)
        elif verb == "grep":
            await fs.grep("x", paths=roots, authority=who)
        else:
            await fs.stat(paths=roots, authority=who)
        return list(asked)

    try:
        await fs.add_mcp("mail", URL, credentials=CountingStore())
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/mail", "ann", "read", authority=SYSTEM)
        monkeypatch.setattr(storage, "rungs_at", _counted)
        for count in (2, 1_000):
            assert await _questions("nowhere", BEN, count) == [count]
            assert await _questions("mail", BEN, count) == [count, count]
        assert await _questions("mail", ANN, 1_000) == [1_000, 1_000], "the question before the open, then the read's"
        assert await _questions("mail", ANN, 1_000) == [1_000], "a live connection asks the read's alone"
    finally:
        await fs.close()


async def test_one_deadline_bounds_the_opens_of_a_glob_or_grep(monkeypatch: pytest.MonkeyPatch) -> None:
    server = HeldServer()
    fs, mail, cal = await _two_servers(monkeypatch, server)
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 100)
    roots = ["/mcp/mail/tools", "/mcp/cal/tools", "/mcp/mail/prompts"]
    try:
        for who, verb in ((ANN, "glob"), (BEN, "grep")):
            asked = len(mail.asked) + len(cal.asked)
            timed = await (
                fs.glob("**", paths=roots, authority=who)
                if verb == "glob"
                else fs.grep("x", paths=roots, authority=who)
            )
            assert [(e.kind, str(e.path)) for e in timed.errors] == [(ErrorKind.timeout, root) for root in roots], verb
            assert len(mail.asked) + len(cal.asked) == asked + 1, "the first open spends the bound of both"
    finally:
        server.release.set()
        await fs.close()


async def test_a_batched_listing_of_the_head_shows_what_a_listing_of_it_alone_shows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, mail, cal = await _two_servers(monkeypatch, RecordingServer())
    _install_fake(fs, FakeOwner(_maps_snapshot("maps")))
    anonymous = Authority.anonymous()
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/mail/tools", "ann", "list", authority=SYSTEM)
        await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)
        for posture, shown in (("none", set[str]()), ("list", {"/mcp/cal", "/mcp/mail", "/mcp/maps"})):
            await fs.set_posture("/mcp", cast("Any", posture), authority=SYSTEM)
            for who in (ANN, BEN, anonymous, SYSTEM):
                alone, batched = await fs.ls("/mcp", authority=who), await fs.ls(paths=["/mcp"], authority=who)
                assert (batched.rows, batched.errors) == (alone.rows, alone.errors), (posture, who)
                assert shown <= {str(row.path) for row in batched.rows}
        assert mail.asked == [] and cal.asked == []
        assert (await fs.ls("/mcp/mail/tools", authority=ANN)).success
        opened = await fs.ls(paths=["/mcp"], authority=ANN)
        assert [str(row.path) for row in opened.rows] == ["/mcp/cal", "/mcp/mail", "/mcp/maps"]
    finally:
        await fs.close()


async def test_a_read_at_a_broken_entry_takes_the_road_of_no_live_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        assert (await fs.ls("/mcp/mail/tools", authority=ANN)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ANN)
        assert owner is not None
        owner.signal_stop()
        await owner.stop(timeout=1.0)
        assert pool.live_owner(ANN) is None, "a connection that ended holds no snapshot a reader is handed"
        now = [1_000.0]
        monkeypatch.setattr(pool, "_clock", lambda: now[0])

        server.override["initialize"] = status(503)
        asked = len(store.asked)
        failed = await fs.ls("/mcp/mail/tools", authority=ANN)
        assert failed.errors[0].kind == ErrorKind.backend_unavailable
        assert len(store.asked) == asked + 1
        before = await fs.ls("/mcp/mail/tools", authority=ANN)
        assert before.errors[0].kind == ErrorKind.backend_unavailable
        assert len(store.asked) == asked + 1, "before the server's instant the store is not asked"

        del server.override["initialize"]
        now[0] += 1.0
        after = await fs.ls("/mcp/mail/tools", authority=ANN)
        assert [str(row.path) for row in after.rows] == ["/mcp/mail/tools/t-ann"]
        assert len(store.asked) == asked + 2
    finally:
        await fs.close()


async def test_a_read_of_rows_whose_list_is_due_compares_first(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, _store = await _mail(monkeypatch)
    try:
        assert (await fs.ls("/mcp/mail/tools", authority=ANN)).success
        owner = fs._mcp.pools["mail"].live_owner(ANN)
        assert owner is not None
        monkeypatch.setattr(owner, "_snapshot_is_due", lambda _now: True)
        lists = len(server.rpc_seen("tools/list"))
        with inbound_token(token_for(ANN)):
            held = await fs.ls("/mcp/mail/tools", authority=ANN)
        await asyncio.sleep(0.05)
        assert [str(row.path) for row in held.rows] == ["/mcp/mail/tools/t-ann"]
        assert len(server.rpc_seen("tools/list")) == lists, "the caller's own token started no walk"
        assert (await fs.ls("/mcp/mail/tools", authority=ANN)).success
        for _ in range(50):
            if len(server.rpc_seen("tools/list")) > lists:
                break
            await asyncio.sleep(0.01)
        assert len(server.rpc_seen("tools/list")) > lists, "with no token held the due list is walked"
    finally:
        await fs.close()


async def test_a_caller_granted_one_tool_reaches_it_by_its_path_and_then_sees_the_road(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, server, _store = await _mail(monkeypatch)
    try:
        await fs.set_posture("/mcp", "none", authority=SYSTEM)
        await fs.grant("/mcp/mail/tools/t-ann", "ann", "contribute", authority=SYSTEM)
        assert (await fs.ls("/mcp", authority=ANN)).rows == ()
        assert server.seen == []
        assert (await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)).success
        assert [str(row.path) for row in (await fs.ls("/mcp", authority=ANN)).rows] == ["/mcp/mail"]

        pool = fs._mcp.pools["mail"]
        monkeypatch.setattr(pool, "_clock", lambda: 10.0**9)
        await fs.grant("/mcp/mail", "ben", "list", authority=SYSTEM)
        assert (await fs.stat("/mcp/mail/tools/t-ben", authority=BEN)).success, "Ben's open closes the idle one"
        await asyncio.sleep(0.05)
        assert pool.live_owner(ANN) is None
        assert (await fs.ls("/mcp", authority=ANN)).rows == (), "the road is not shown once the connection closed"
    finally:
        await fs.close()


async def test_a_walk_answered_401_drops_that_callers_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server, store = await _mail(monkeypatch)
    try:
        assert (await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)).success
        assert (await fs.stat("/mcp/mail/tools/t-ben", authority=BEN)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ANN)
        assert owner is not None
        server.override["tools/list"] = status(401)
        assert await owner.walk_now() is False
        assert pool.live_owner(ANN) is None, "no last list is shown while the connection is ended"
        assert pool.live_owner(BEN) is not None, "another caller's connection stands"
        for _ in range(200):
            if owner.is_done:
                break
            await asyncio.sleep(0.01)
        assert owner.is_done and [s for s in server.seen if s.method == "DELETE"] == [], "no closing request"
        assert store.rejected_with == [], "a walk nobody waits on tells the store nothing"
        list_by_caller(server)
        asked, opens = len(store.asked), len(server.rpc_seen("initialize"))
        again = await fs.stat("/mcp/mail/tools/t-ann", authority=ANN)
        assert again.success, "no instant was set: the next operation asks the store and opens"
        assert (len(store.asked), len(server.rpc_seen("initialize"))) == (asked + 1, opens + 1)
    finally:
        await fs.close()
