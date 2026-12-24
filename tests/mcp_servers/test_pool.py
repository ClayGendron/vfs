"""One connection for each caller of a server that acts as its caller: bounded, shared while opening, and ended."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.clocks import MovedClock
from tests.support.mcp_http import RESOURCE_URI, RecordingServer, SeenRequest, status
from tests.support.per_caller import CountingStore, HeldServer, list_by_caller, token_for
from vfs import AsyncVirtualFileSystem, Authority, Credential, CredentialRequest, Principal
from vfs.credentials import inbound_credential, inbound_token
from vfs.deadline import Deadline
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import pool as pool_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.carrier import MCP_LIVE_CREDENTIALS, Carrier
from vfs.mcp_servers.pool import (
    CALLER_REFUSED_DETAIL,
    LOST_DETAIL,
    MCP_CALLER_IDLE_MS,
    STORE_FAILED_DETAIL,
    TOO_LARGE_DETAIL,
    UNREACHABLE_DETAIL,
    Answered,
    CallerKey,
    CallerPool,
    PoolRefusal,
    SnapshotShelf,
    caller_key,
)
from vfs.mcp_servers.registry import McpRegistry
from vfs.mcp_servers.snapshot import ServerSnapshot, build_snapshot, resource_id_of
from vfs.results import ErrorKind

if TYPE_CHECKING:
    import httpx2

SYSTEM = Authority.system()
TOOL = "/mcp/mail/tools/act"
URL = "https://mail.example/mcp"
_PROBE: contextvars.ContextVar[str] = contextvars.ContextVar("pool_test_probe", default="unset")


def _who(name: str) -> Authority:
    return Authority.of(Principal(name))


def _key(who: Authority) -> CallerKey:
    key = caller_key(who)
    assert key is not None
    return key


async def _mail(
    monkeypatch: pytest.MonkeyPatch, store: CountingStore, server: RecordingServer | None = None, **kwargs: Any
) -> tuple[AsyncVirtualFileSystem, RecordingServer]:
    served = RecordingServer() if server is None else server
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: served)
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", URL, credentials=store, **kwargs)
    return fs, served


def _deletes(server: RecordingServer) -> int:
    return sum(1 for seen in server.seen if seen.method == "DELETE")


async def _settled(predicate: Any) -> None:
    for _ in range(300):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the pool did not settle")


async def test_the_pool_is_bounded_and_a_closed_caller_opens_again(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore(none_for={"zed"})
    fs, server = await _mail(monkeypatch, store, caller_connections=3)
    try:
        pool = fs._mcp.pools["mail"]
        for name in ("ann", "ben", "cat"):
            assert (await fs.exec(TOOL, authority=_who(name))).success
        assert pool.held() == 3
        refused = await fs.exec(TOOL, authority=_who("zed"))
        assert refused.errors[0].kind == ErrorKind.permission_denied
        assert pool.held() == 3 and _deletes(server) == 0, "a caller the host holds nothing for closes no one"
        assert (await fs.exec(TOOL, authority=_who("dan"))).success
        assert pool.held() <= 3
        await _settled(lambda: _deletes(server) == 1)
        assert pool.live_owner(_who("ann")) is None, "the one idle longest was closed"
        assert all(pool.live_owner(_who(n)) is not None for n in ("ben", "cat", "dan"))
        opens = len(server.rpc_seen("initialize"))
        assert (await fs.exec(TOOL, authority=_who("ann"))).success
        assert len(server.rpc_seen("initialize")) == opens + 1 and pool.held() <= 3
    finally:
        await fs.close()


async def test_with_every_connection_busy_an_open_waits_and_then_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    server = HeldServer()
    fs, _ = await _mail(monkeypatch, CountingStore(), server, caller_connections=1)
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 150)
    try:
        first = asyncio.create_task(fs.exec(TOOL, authority=_who("ann")))
        await _settled(lambda: fs._mcp.pools["mail"].held() == 1)
        second = await fs.exec(TOOL, authority=_who("ben"))
        assert (second.exit_code, second.errors[0].kind) == (124, ErrorKind.timeout)
        server.release.set()
        await first
    finally:
        server.release.set()
        await fs.close()


async def test_two_first_operations_of_one_caller_share_one_open(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        ann = _who("ann")
        stats = await asyncio.gather(*(fs.stat(TOOL, authority=ann) for _ in range(4)))
        assert all(s.success for s in stats)
        assert len(server.rpc_seen("initialize")) == 1
        assert len(store.asked) == 4, "each operation that joins an open asks the store first"
    finally:
        await fs.close()


async def test_an_open_outlives_the_call_whose_deadline_passed(monkeypatch: pytest.MonkeyPatch) -> None:
    server = HeldServer()
    fs, _ = await _mail(monkeypatch, CountingStore(), server)
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 100)
    try:
        ann = _who("ann")
        timed_out = await fs.exec(TOOL, authority=ann)
        assert (timed_out.exit_code, timed_out.errors[0].kind) == (124, ErrorKind.timeout)
        server.release.set()
        pool = fs._mcp.pools["mail"]
        await _settled(lambda: pool.live_owner(ann) is not None)
        assert (await fs.exec(TOOL, authority=ann)).success
        assert len(server.rpc_seen("initialize")) == 1
    finally:
        server.release.set()
        await fs.close()


async def test_a_cancelled_caller_leaves_its_open_running(monkeypatch: pytest.MonkeyPatch) -> None:
    server = HeldServer()
    fs, _ = await _mail(monkeypatch, CountingStore(), server)
    try:
        ann = _who("ann")
        task = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: len(server.seen) == 1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        server.release.set()
        await _settled(lambda: fs._mcp.pools["mail"].live_owner(ann) is not None)
        assert len(server.rpc_seen("initialize")) == 1
    finally:
        server.release.set()
        await fs.close()


async def test_an_owner_starts_in_an_empty_context(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, object]] = []
    server = RecordingServer()

    def _initialize(request: httpx2.Request, _body: Any) -> None:
        seen.append((_PROBE.get(), inbound_credential()))

    server.override["initialize"] = _initialize
    fs, _ = await _mail(monkeypatch, CountingStore(), server)
    try:
        _PROBE.set("the call's own")
        with inbound_token("the-callers-own-token-1"):
            assert (await fs.exec(TOOL, authority=_who("ann"))).success
        assert seen == [("unset", None)]
    finally:
        await fs.close()


async def test_a_server_that_refuses_connections_is_tried_once_for_ten_callers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The clock stands still, so every call is inside the wait the first one set, however slow the machine.
    monkeypatch.setattr(pool_module, "_now", lambda: 1000.0)
    server = RecordingServer()
    server.override["initialize"] = status(503)
    store = CountingStore()
    fs, _ = await _mail(monkeypatch, store, server)
    try:
        answers = [await fs.exec(TOOL, authority=_who(f"c{i}")) for i in range(10)]
        assert all((a.exit_code, a.errors[0].kind) == (126, ErrorKind.backend_unavailable) for a in answers)
        assert all(a.errors[0].message.endswith(UNREACHABLE_DETAIL) for a in answers)
        assert len(server.rpc_seen("initialize")) == 1 and len(store.asked) == 1
    finally:
        await fs.close()

    # A caller the server answered 401 at its open is refused before its instant, the store not asked.
    server = RecordingServer()
    server.override["initialize"] = status(401)
    store = CountingStore()
    fs, _ = await _mail(monkeypatch, store, server)
    try:
        ann = _who("ann")
        first = await fs.exec(TOOL, authority=ann)
        assert (first.exit_code, first.errors[0].kind) == (126, ErrorKind.permission_denied)
        assert first.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert len(store.rejected_with) == 1
        assert store.rejected_with[0] == (store.asked[0], store.answered[0])
        again = await fs.exec(TOOL, authority=ann)
        assert again.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert len(store.asked) == 1 and len(server.rpc_seen("initialize")) == 1
        assert fs._mcp.pools["mail"].held() == 1, "the refused caller's entry counts toward the size"
        ben = await fs.exec(TOOL, authority=_who("ben"))
        assert ben.errors[0].kind == ErrorKind.permission_denied and len(store.asked) == 2
    finally:
        await fs.close()


async def test_remove_and_close_join_every_owner_within_one_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server = await _mail(monkeypatch, CountingStore())
    try:
        for name in ("ann", "ben", "cat"):
            assert (await fs.exec(TOOL, authority=_who(name))).success
        pool = fs._mcp.pools["mail"]
        owners = [pool.live_owner(_who(name)) for name in ("ann", "ben", "cat")]
        await fs.remove_mcp("mail")
        assert all(owner is not None and owner.is_done for owner in owners)
        assert pool.is_done and fs.mcp_servers() == ()
        assert _deletes(server) == 3
    finally:
        await fs.close()

    fs, server = await _mail(monkeypatch, CountingStore())
    for name in ("ann", "ben"):
        assert (await fs.exec(TOOL, authority=_who(name))).success
    pool = fs._mcp.pools["mail"]
    owners = [pool.live_owner(_who(name)) for name in ("ann", "ben")]
    await fs.close()
    assert all(owner is not None and owner.is_done for owner in owners)
    assert pool.is_done and _deletes(server) == 2


class _HoldsDeletes(RecordingServer):
    """A server that answers the DELETE of each caller in *names* only once that caller's event is set."""

    def __init__(self, *names: str) -> None:
        super().__init__()
        self.release = {name: asyncio.Event() for name in names}

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "DELETE":
            for name, release in self.release.items():
                if f"user-{name}" in request.headers["authorization"]:
                    await release.wait()
        return await super().handle_async_request(request)


async def test_a_close_that_timed_out_waits_again_and_each_wait_ends_at_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _HoldsDeletes("ann")
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    # The connection itself would take a minute to give up, so only the close's own bound can end a close.
    monkeypatch.setattr(owner_module, "_LEAVE_MS", 60_000)
    fs = AsyncVirtualFileSystem(close_timeout=0.05)
    await fs.add_mcp("mail", URL, credentials=CountingStore())
    try:
        assert (await fs.exec(TOOL, authority=_who("ann"))).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(_who("ann"))
        assert owner is not None
        with pytest.raises(TimeoutError):
            await fs.remove_mcp("mail")
        for _ in range(2):
            with pytest.raises(TimeoutError):
                await fs.close()
            assert not owner.is_done and not pool.is_done, "a connection that still runs is not called closed"
    finally:
        server.release["ann"].set()
    await _settled(lambda: pool.is_done)
    assert owner.is_done
    await fs.close()


# Seconds no slow runner uses up: a wait past it was ended by a test that moved the clock.
_LONG_CLOSE = 300.0


def _owner_tasks() -> list[str]:
    return [task.get_name() for task in asyncio.all_tasks() if task.get_name().startswith("vfs-mcp-owner")]


async def _waits_for_a_server(closing: asyncio.Task[None]) -> None:
    """Wait until *closing* has closed every storage and waits for a connected server alone."""

    def _parts() -> set[str]:
        names = {getattr(task.get_coro(), "__name__", "") for task in asyncio.all_tasks()}
        return names & {"_close_one", "_close_mcp"}

    await _settled(lambda: closing.done() or _parts() == {"_close_mcp"})
    assert not closing.done(), "the close returned while a connection was still ending"


async def _outlives_its_close(
    fs: AsyncVirtualFileSystem, clock: MovedClock, dropped_for: str
) -> tuple[CallerPool[Any], Any]:
    """Have ann's connection dropped for ben's, its closing request held past the bound; the pool and ann's owner."""
    pool = fs._mcp.pools["mail"]
    assert (await fs.exec(TOOL, authority=_who("ann"))).success
    owner = pool.live_owner(_who("ann"))
    if dropped_for == "idleness":
        clock.advance(MCP_CALLER_IDLE_MS / 1000.0 + 1)
    bens = asyncio.create_task(fs.exec(TOOL, authority=_who("ben")))
    while not pool._closing:
        assert not bens.done(), "ben was answered before ann's connection was dropped"
        await asyncio.sleep(0)
    # One turn more, in which the close reads the clock and sets its bound.
    await asyncio.sleep(0)
    # For room, ben's open waits for the place; else it is under way, and must be done before the clock moves.
    if dropped_for == "idleness":
        assert (await bens).success
    clock.advance(_LONG_CLOSE + 1)
    await _settled(lambda: not pool._closing)
    assert (await bens).success, "the place is free at the bound"
    assert owner is not None and not owner.is_done
    return pool, owner


@pytest.mark.parametrize("dropped_for", ["room", "idleness"])
async def test_a_close_waits_for_a_connection_dropped_earlier_and_raises_until_it_has_ended(
    monkeypatch: pytest.MonkeyPatch, dropped_for: str
) -> None:
    server = _HoldsDeletes("ann")
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    monkeypatch.setattr(owner_module, "_LEAVE_MS", 10**9)
    clock = MovedClock(monkeypatch)
    fs = AsyncVirtualFileSystem(close_timeout=_LONG_CLOSE)
    # A long deadline, since ben's call waits for the place until the bound of ann's close has passed.
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 10**9)
    try:
        await fs.add_mcp("mail", URL, credentials=CountingStore(), caller_connections=1 if dropped_for == "room" else 2)
        _, owner = await _outlives_its_close(fs, clock, dropped_for)
        for _ in range(2):
            closing = asyncio.create_task(fs.close())
            await _waits_for_a_server(closing)
            clock.advance(_LONG_CLOSE + 1)
            with pytest.raises(TimeoutError):
                await closing
            assert not owner.is_done
        closing = asyncio.create_task(fs.close())
        await _waits_for_a_server(closing)
        server.release["ann"].set()
        await closing
        assert owner.is_done and _owner_tasks() == [] and fs._mcp.drain_for_close() == {}
    finally:
        server.release["ann"].set()
        await fs.close()


@pytest.mark.parametrize("held", [("ann",), ("ann", "ben")])
async def test_a_removal_waits_for_no_dropped_connection_and_leaves_it_to_the_close(
    monkeypatch: pytest.MonkeyPatch, held: tuple[str, ...]
) -> None:
    server = _HoldsDeletes(*held)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    monkeypatch.setattr(owner_module, "_LEAVE_MS", 10**9)
    clock = MovedClock(monkeypatch)
    fs = AsyncVirtualFileSystem(close_timeout=_LONG_CLOSE)
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 10**9)
    try:
        await fs.add_mcp("mail", URL, credentials=CountingStore(), caller_connections=1)
        pool, owner = await _outlives_its_close(fs, clock, "room")
        if held == ("ann",):
            await fs.remove_mcp("mail")
        else:
            # Ben's connection was open, so the removal waits for it, and the name is taken until it has ended.
            removing = asyncio.create_task(fs.remove_mcp("mail"))
            await _settled(lambda: "mail" in fs._mcp.ending)
            clock.advance(_LONG_CLOSE + 1)
            with pytest.raises(TimeoutError):
                await removing
            with pytest.raises(ValueError, match="in transition"):
                await fs.add_mcp("mail", URL, credentials=CountingStore())
            server.release["ben"].set()
            await _settled(lambda: pool.is_done)
        assert not owner.is_done
        await _settled(lambda: "mail" not in fs._mcp.ending)
        await fs.add_mcp("mail", URL, credentials=CountingStore())

        closing = asyncio.create_task(fs.close())
        await _waits_for_a_server(closing)
        clock.advance(_LONG_CLOSE + 1)
        with pytest.raises(TimeoutError):
            await closing
        server.release["ann"].set()
        await _settled(lambda: owner.is_done)
        await _settled(lambda: fs._mcp.drain_for_close() == {})
        await fs.close()
        assert _owner_tasks() == []
    finally:
        for release in server.release.values():
            release.set()
        await fs.close()


async def test_how_a_connection_ends_says_what_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    store = CountingStore()
    fs, server = await _mail(monkeypatch, store)
    try:
        pool = fs._mcp.pools["mail"]
        assert (await fs.exec(TOOL, authority=_who("ann"))).success
        store.none_for = {"ann"}
        await fs.exec(TOOL, authority=_who("ann"))
        await _settled(lambda: not pool._closing)
        assert _deletes(server) == 0, "a None sends no closing request"

        assert (await fs.exec(TOOL, authority=_who("ben"))).success
        later = pool._clock() + MCP_CALLER_IDLE_MS / 1000.0 + 1
        monkeypatch.setattr(pool, "_clock", lambda: later)
        assert (await fs.exec(TOOL, authority=_who("cat"))).success
        await _settled(lambda: _deletes(server) == 1)
        assert pool.live_owner(_who("ben")) is None, "a connection unused past the idle bound is closed"
    finally:
        await fs.close()


@dataclass(eq=False)
class _FakeOwner:
    """An owner with no SDK whose start succeeds, refuses its credential, fails or waits, as a test says."""

    carrier: Any
    outcome: str = "ok"
    gate: asyncio.Event | None = None
    stopped: bool = False
    fail_stop: bool = False
    stop_gate: asyncio.Event | None = None
    credential_refused: bool = False
    lists_too_large: bool = False
    is_connected: bool = False
    has_snapshot: bool = False

    @property
    def snapshot(self) -> Any:
        return None

    async def start(self) -> None:
        if self.gate is not None:
            await self.gate.wait()
        if self.outcome == "ok":
            self.is_connected = self.has_snapshot = True
            return
        self.credential_refused = self.outcome == "refused"
        raise ConnectionError("mail: fixed phrase")

    def signal_stop(self) -> None:
        self.stopped = True

    async def stop(self, *, timeout: float | None) -> None:
        self.stopped = True
        if self.stop_gate is not None:
            await self.stop_gate.wait()
        if self.fail_stop:
            raise TimeoutError


def _pool(store: Any, **kwargs: Any) -> tuple[CallerPool[_FakeOwner], list[_FakeOwner]]:
    made: list[_FakeOwner] = []
    settings: dict[str, Any] = {"outcome": "ok", **kwargs.pop("owner", {})}

    def make_owner(carrier: Any) -> _FakeOwner:
        made.append(_FakeOwner(carrier, **settings))
        return made[-1]

    return CallerPool("mail", URL, store, make_owner=make_owner, close_timeout=1.0, **kwargs), made


def _refused(answer: object) -> PoolRefusal:
    assert isinstance(answer, PoolRefusal), answer
    return answer


def _made(made: list[_FakeOwner], carrier: Any, gate: asyncio.Event | None = None) -> _FakeOwner:
    made.append(_FakeOwner(carrier, gate=gate))
    return made[-1]


def _made_refused(made: list[_FakeOwner], carrier: Any) -> _FakeOwner:
    made.append(_FakeOwner(carrier, outcome="refused"))
    return made[-1]


def _soon(seconds: float = 60.0) -> Deadline:
    """A deadline no test means to pass, unless it says how short: the first open of a process imports the SDK."""
    return Deadline.after(seconds)


class _RaisingRejected(CountingStore):
    async def rejected(self, request: Any, credential: Any) -> None:
        raise LookupError(PLANTED)


class _SlowRejected(CountingStore):
    async def rejected(self, request: Any, credential: Any) -> None:
        await asyncio.Event().wait()


PLANTED = "planted-rejected-words-9d2e"


async def test_the_pools_rarer_roads(caplog: pytest.LogCaptureFixture) -> None:
    ann, ben = _who("ann"), _who("ben")

    # A store that raises TimeoutError itself failed; it is no deadline of the operation's.
    pool, _ = _pool(CountingStore(raises=TimeoutError()))
    refused = await pool.open(ann, _soon())
    assert isinstance(refused, PoolRefusal) and refused.detail == STORE_FAILED_DETAIL

    # A stopped pool opens nothing; a caller with no name is refused by credential() as by open().
    pool, made = _pool(CountingStore())
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    assert _refused(await pool.credential(Authority.anonymous(), _soon())).kind == ErrorKind.unauthenticated
    with pool.using(ben):
        pass
    called: list[object] = []
    pool.add_done_callback(called.append)
    await pool.stop(timeout=1.0)
    pool.add_done_callback(called.append)
    await asyncio.sleep(0)
    assert _refused(await pool.open(ann, _soon())).detail == LOST_DETAIL and made[0].stopped and called

    # A broken connection is dropped and opened again; one whose close fails still frees its place.
    pool, made = _pool(CountingStore())
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    made[0].is_connected = False
    made[0].fail_stop = True
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    assert len(made) == 2

    # An operation of a caller whose connection is closing waits for the close, under its deadline.
    pool, made = _pool(CountingStore(), size=1)
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    gate = asyncio.Event()
    made[0].stop_gate = gate
    ben_open = asyncio.create_task(pool.open(ben, _soon()))
    await asyncio.sleep(0.01)
    assert pool.held() == 1, "the closing connection holds its place until its close has ended"
    assert _refused(await pool.open(ann, _soon(0.05))).kind == ErrorKind.timeout
    gate.set()
    assert not isinstance(await ben_open, PoolRefusal)

    # A 401 whose starter left before it arrived keeps no entry; a joiner is answered a lost connection.
    gate = asyncio.Event()
    pool, made = _pool(CountingStore(), owner={"outcome": "refused", "gate": gate})
    starter = await pool.open(ann, _soon(0.05))
    assert _refused(starter).kind == ErrorKind.timeout
    joiner = asyncio.create_task(pool.open(ann, _soon()))
    await asyncio.sleep(0.01)
    gate.set()
    assert _refused(await joiner).detail == LOST_DETAIL and pool.held() == 0

    # A rejected that raises logs its type alone; one held past the deadline is cancelled.
    for store in (_RaisingRejected(), _SlowRejected()):
        pool, _ = _pool(store, owner={"outcome": "refused"})
        caplog.clear()
        answered = await pool.open(ann, _soon(0.1))
        assert _refused(answered).detail == CALLER_REFUSED_DETAIL
        assert all(PLANTED not in r.getMessage() for r in caplog.records)
    pool, _ = _pool(_StoreWithNoRejected(), owner={"outcome": "refused"})
    assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL

    # A cancelled open answers its waiters a lost connection.
    gate = asyncio.Event()
    pool, _ = _pool(CountingStore(), owner={"gate": gate})
    waiting = asyncio.create_task(pool.open(ann, _soon()))
    await asyncio.sleep(0.01)
    pool.signal_stop()
    assert _refused(await waiting).detail == LOST_DETAIL


class _StoreWithNoRejected:
    async def get(self, request: Any) -> Any:
        return Credential.bearer("a-token-1")


async def test_a_pool_stopped_while_the_store_is_asked_opens_nothing() -> None:
    hold = asyncio.Event()
    store = CountingStore(hold=hold)
    pool, made = _pool(store)
    opening = asyncio.create_task(pool.open(_who("ann"), _soon()))
    await _settled(lambda: store.asked)
    await pool.stop(timeout=1.0)
    hold.set()
    assert _refused(await opening).detail == LOST_DETAIL
    assert made == [] and pool.held() == 0


async def test_a_pool_stopped_while_an_open_waits_for_room_opens_nothing() -> None:
    pool, made = _pool(CountingStore(), size=1)
    assert not isinstance(await pool.open(_who("ann"), _soon()), PoolRefusal)
    made[0].stop_gate = gate = asyncio.Event()
    waiting = asyncio.create_task(pool.open(_who("ben"), _soon()))
    await _settled(lambda: made[0].stopped)
    stopping = asyncio.create_task(pool.stop(timeout=1.0))
    await asyncio.sleep(0)
    gate.set()
    await stopping
    assert _refused(await waiting).detail == LOST_DETAIL and len(made) == 1


async def test_a_stop_wakes_an_open_that_waits_for_a_busy_connection() -> None:
    ann = _who("ann")
    pool, made = _pool(CountingStore(), size=1)
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    with pool.using(ann):
        waiting = asyncio.create_task(pool.open(_who("ben"), _soon()))
        await asyncio.sleep(0.01)
        assert not waiting.done()
        await pool.stop(timeout=1.0)
        assert _refused(await waiting).detail == LOST_DETAIL
    assert len(made) == 1


async def test_first_operations_of_one_caller_that_wait_for_room_share_one_open() -> None:
    pool, made = _pool(CountingStore(), size=2)
    for name in ("ann", "ben"):
        assert not isinstance(await pool.open(_who(name), _soon()), PoolRefusal)
    made[0].stop_gate = made[1].stop_gate = gate = asyncio.Event()
    waiting = [asyncio.create_task(pool.open(_who("cat"), _soon())) for _ in range(4)]
    await _settled(lambda: made[0].stopped)
    gate.set()
    answers = await asyncio.gather(*waiting)
    assert len(made) == 3, "one caller holds one connection, however many of its operations waited"
    assert all(not isinstance(answer, PoolRefusal) and answer[0] is made[2] for answer in answers)
    assert pool.held() == 2 and not made[1].stopped, "one place was needed, so one connection was closed"
    await pool.stop(timeout=1.0)
    assert all(owner.stopped for owner in made)


async def test_a_connection_that_breaks_while_the_store_is_asked_is_ended_before_the_next_opens() -> None:
    ann = _who("ann")
    store = CountingStore()
    pool, made = _pool(store)
    store.hold = hold = asyncio.Event()
    waiting = [asyncio.create_task(pool.open(ann, _soon())) for _ in range(2)]
    await _settled(lambda: len(store.asked) == 2)
    store.hold = None
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    made[0].is_connected = False
    hold.set()
    answers = await asyncio.gather(*waiting)
    assert made[0].stopped, "a broken connection is never replaced without being ended"
    assert len(made) == 2 and all(not isinstance(a, PoolRefusal) and a[0] is made[1] for a in answers)


async def test_a_caller_refused_while_another_of_its_operations_asks_the_store_is_not_opened_again() -> None:
    ann = _who("ann")
    store = CountingStore()
    pool, made = _pool(store, owner={"outcome": "refused"})
    store.hold = hold = asyncio.Event()
    late = asyncio.create_task(pool.open(ann, _soon()))
    await _settled(lambda: store.asked)
    store.hold = None
    assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
    hold.set()
    assert _refused(await late).detail == CALLER_REFUSED_DETAIL
    assert len(made) == 1, "no operation is sent before the caller's instant"


async def test_a_server_removed_while_the_store_is_asked_is_sent_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    hold = asyncio.Event()
    store = CountingStore(hold=hold)
    fs, server = await _mail(monkeypatch, store)
    try:
        calling = asyncio.create_task(fs.exec(TOOL, authority=_who("ann")))
        await _settled(lambda: store.asked)
        await fs.remove_mcp("mail")
        hold.set()
        answer = await calling
        assert not answer.success and answer.errors[0].kind == ErrorKind.backend_unavailable
        assert server.seen == [], "a removed server is sent nothing"
    finally:
        await fs.close()


async def test_a_server_that_fails_while_the_store_is_asked_is_not_tried_by_each_that_asked() -> None:
    hold = asyncio.Event()
    store = CountingStore(hold=hold)
    pool, made = _pool(store, owner={"outcome": "failed"})
    late = [asyncio.create_task(pool.open(_who(f"caller-{number}"), _soon())) for number in range(5)]
    await _settled(lambda: len(store.asked) == 5)
    store.hold = None
    assert _refused(await pool.open(_who("ann"), _soon())).detail == UNREACHABLE_DETAIL
    hold.set()
    assert {_refused(answer).detail for answer in await asyncio.gather(*late)} == {UNREACHABLE_DETAIL}
    assert len(made) == 1, "the server's wait is read again once the store has answered"


async def test_a_refused_caller_opens_again_in_the_place_it_holds() -> None:
    now = [100.0]
    ann, ben = _who("ann"), _who("ben")
    pool, made = _pool(CountingStore(), size=2, clock=lambda: now[0])
    assert not isinstance(await pool.open(ben, _soon()), PoolRefusal)
    pool._make_owner = partial(_made_refused, made)
    for wait in (0.25, 0.5, 1.0):
        assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
        assert pool._entries[_key(ann)].instant == now[0] + wait, "its own wait is kept, and doubles"
        now[0] += wait
    pool._make_owner = partial(_made, made)
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    assert pool.held() == 2 and pool.live_owner(ben) is not None, "no other caller's connection is closed for it"


async def test_an_operation_cancelled_as_its_open_is_cancelled_stays_cancelled() -> None:
    ann = _who("ann")
    pool, made = _pool(CountingStore(), owner={"gate": asyncio.Event()})
    opening = asyncio.create_task(pool.open(ann, _soon()))
    await _settled(lambda: made)
    started = pool._entries[_key(ann)].opening
    assert started is not None
    # The request arrives in the loop turn in which the open's own cancellation reaches the operation.
    started.add_done_callback(lambda _done: opening.cancel())
    pool.signal_stop()
    with pytest.raises(asyncio.CancelledError):
        await opening

    # A request the operation's task took before it asked the pool is no request to end the operation.
    pool, made = _pool(CountingStore(), owner={"gate": asyncio.Event()})

    async def _went_on() -> object:
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.Event().wait()
        return await pool.open(ann, _soon())

    earlier = asyncio.create_task(_went_on())
    await asyncio.sleep(0)
    earlier.cancel()
    await _settled(lambda: made)
    pool.signal_stop()
    assert _refused(await earlier).detail == LOST_DETAIL


async def test_opens_that_fail_side_by_side_are_one_failure_of_the_server() -> None:
    now = [100.0]
    gate = asyncio.Event()
    pool, made = _pool(CountingStore(), owner={"outcome": "failed", "gate": gate}, clock=lambda: now[0])
    first = [asyncio.create_task(pool.open(_who(f"caller-{number}"), _soon())) for number in range(8)]
    await _settled(lambda: len(made) == 8)
    gate.set()
    assert {_refused(answer).detail for answer in await asyncio.gather(*first)} == {UNREACHABLE_DETAIL}

    # The server is tried again after the first wait, and only a failure of that attempt doubles it.
    for wait in (0.25, 0.5, 1.0):
        opened = len(made)
        now[0] += wait - 0.001
        assert _refused(await pool.open(_who("dan"), _soon())).detail == UNREACHABLE_DETAIL
        assert len(made) == opened
        now[0] += 0.001
        assert _refused(await pool.open(_who("dan"), _soon())).detail == UNREACHABLE_DETAIL
        assert len(made) == opened + 1


async def test_a_server_removed_before_a_read_opens_it_answers_an_error_and_raises_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hold = asyncio.Event()
    store = CountingStore(hold=hold)
    fs, server = await _mail(monkeypatch, store)
    ann, other = _who("ann"), "/mcp/other/tools/act"
    try:
        # A batch opens the servers it names one after another, so the second goes while the first is asked for.
        await fs.add_mcp("other", "https://other.example/mcp", credentials=CountingStore())
        reading = asyncio.create_task(fs.read(paths=[TOOL, other], authority=ann))
        await _settled(lambda: store.asked)
        await fs.remove_mcp("other")
        hold.set()
        answer = await reading
        assert [(error.path, error.kind) for error in answer.errors] == [(other, ErrorKind.backend_unavailable)]

        # The same for one path, whose rights are asked before its server is opened.
        await fs.add_mcp("other", "https://other.example/mcp", credentials=CountingStore())
        listing = asyncio.create_task(fs.ls("/mcp/other/tools", authority=ann))
        await asyncio.sleep(0)
        await fs.remove_mcp("other")
        listed = await listing
        assert not listed.success and server.rpc_seen("tools/call") == []
    finally:
        hold.set()
        await fs.close()


async def test_a_caller_whose_own_token_the_store_answers_ends_the_connection_that_carried_it() -> None:
    pool, made = _pool(_StoreWithNoRejected())
    ann = _who("ann")
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    made[0].carrier.begin(Credential.bearer("a-token-1"))
    with inbound_token("a-token-1"):
        refused = await pool.credential(ann, _soon())
    assert isinstance(refused, PoolRefusal) and refused.detail == STORE_FAILED_DETAIL
    assert pool.live_owner(ann) is None and made[0].carrier.stopped


def test_a_sixty_fifth_credential_waits() -> None:
    carrier = Carrier(URL, Credential.bearer("tok-0"))
    open_requests = [carrier.begin(Credential.bearer(f"tok-{i}")) for i in range(1, MCP_LIVE_CREDENTIALS)]
    assert None not in open_requests and len(carrier.kept()) == MCP_LIVE_CREDENTIALS
    assert carrier.begin(Credential.bearer("tok-65")) is None
    assert carrier.has_room_for(Credential.bearer("tok-3"))

    async def _waits() -> None:
        assert not await carrier.wait_for_room(Credential.bearer("tok-65"), _soon(0.05))
        waiter = asyncio.create_task(carrier.wait_for_room(Credential.bearer("tok-65"), _soon()))
        await asyncio.sleep(0.01)
        for number in open_requests:
            assert number is not None
            carrier.end(number)
        assert await waiter
        assert len(carrier.kept()) == 1, "each is forgotten once no open request is beside it, but the last"

    asyncio.run(_waits())


def test_an_earlier_credential_is_kept_while_a_request_beside_it_is_open() -> None:
    carrier = Carrier(URL, Credential.bearer("first-1"))
    first = carrier.begin(Credential.bearer("first-1"))
    second = carrier.begin(Credential.bearer("second-2"))
    assert first is not None and second is not None
    assert len(carrier.kept()) == 2
    carrier.end(second)
    assert len(carrier.kept()) == 2, "the first is beside an open request, the second is the last handed"
    carrier.end(first)
    assert [c.same_as(Credential.bearer("second-2")) for c in carrier.kept()] == [True]
    for _ in range(100):
        carrier.end(carrier.begin(Credential.bearer("second-2")) or 0)
    assert len(carrier.kept()) == 1, "a store that wraps one token anew holds one"


async def test_a_request_whose_credential_finds_no_room_at_its_send_is_not_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, server = await _mail(monkeypatch, CountingStore())
    try:
        ann = _who("ann")
        assert (await fs.stat(TOOL, authority=ann)).success
        monkeypatch.setattr(Carrier, "begin", lambda _self, _credential: None)
        called = await fs.exec(TOOL, authority=ann)
        assert (called.exit_code, called.errors[0].kind) == (124, ErrorKind.timeout)
        read = await fs.read("/mcp/mail/resources/" + resource_id_of(RESOURCE_URI), authority=ann)
        assert read.errors[0].kind == ErrorKind.timeout
        assert server.rpc_seen("tools/call") == [] and server.rpc_seen("resources/read") == []
    finally:
        await fs.close()

    # A walk the call starts finds no room for the call's credential at its send: nothing is called, and no walk failed.
    monkeypatch.undo()
    fs, server = await _mail(monkeypatch, CountingStore(), list_floor_ms=0)
    try:
        ann = _who("ann")
        assert (await fs.stat(TOOL, authority=ann)).success
        owner = fs._mcp.pools["mail"].live_owner(ann)
        assert owner is not None
        await _settled(lambda: not owner.is_walking)
        walks = len(server.rpc_seen("tools/list"))
        monkeypatch.setattr(Carrier, "begin", lambda _self, _credential: None)
        freshness = await owner.ensure_fresh_snapshot(_soon(), credential=Credential.bearer("tok-ann-2"))
        assert freshness == "walk_failed" and len(server.rpc_seen("tools/list")) == walks
        assert not owner.last_walk_failed, "a walk that sent nothing marks no walk failed"

        async def _no_room(_self: Carrier, _credential: Credential, _deadline: Deadline) -> bool:
            return False

        monkeypatch.setattr(Carrier, "wait_for_room", _no_room)
        monkeypatch.setattr(Carrier, "has_room_for", lambda _self, _credential: False)
        late = await owner.ensure_fresh_snapshot(_soon(), credential=Credential.bearer("tok-ann-3"))
        assert late == "timeout" and len(server.rpc_seen("tools/list")) == walks
    finally:
        await fs.close()


async def test_a_server_registered_as_its_file_system_closes_is_not_published() -> None:
    registry = McpRegistry()
    answers = iter((True, False))
    with pytest.raises(ValueError, match="closed"):
        await registry.add(
            lock=asyncio.Lock(),
            is_open=lambda: next(answers),
            close_timeout=1.0,
            name="mail",
            server=URL,
            credentials=CountingStore(),
        )
    assert registry.names() == ()


async def test_after_a_failed_open_one_open_at_a_time_is_started_for_the_server() -> None:
    now = [100.0]
    gate = asyncio.Event()
    pool, made = _pool(CountingStore(), owner={"outcome": "failed"}, clock=lambda: now[0])
    ann, ben, cat = _who("ann"), _who("ben"), _who("cat")
    assert _refused(await pool.open(ann, _soon())).detail == UNREACHABLE_DETAIL
    assert _refused(await pool.open(ben, _soon())).detail == UNREACHABLE_DETAIL and len(made) == 1
    now[0] += 1.0
    pool._make_owner = partial(_made, made, gate=gate)
    trying = asyncio.create_task(pool.open(ben, _soon()))
    await asyncio.sleep(0.01)
    assert _refused(await pool.open(cat, _soon())).detail == UNREACHABLE_DETAIL, "one open at a time after a failure"
    gate.set()
    assert not isinstance(await trying, PoolRefusal)
    assert not isinstance(await pool.open(cat, _soon()), PoolRefusal)


async def test_a_refused_callers_entry_is_closed_when_idle_and_a_caller_waits_for_its_own_close() -> None:
    now = [100.0]
    pool, made = _pool(CountingStore(), owner={"outcome": "refused"}, clock=lambda: now[0])
    ann = _who("ann")
    assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
    assert pool.held() == 1
    now[0] += MCP_CALLER_IDLE_MS / 1000.0 + 1
    pool._make_owner = partial(_made, made)
    assert not isinstance(await pool.open(_who("ben"), _soon()), PoolRefusal)
    assert pool.held() == 1, "the refused caller's idle entry was removed"

    # A caller's own connection closed for idleness is waited for, then opened again.
    gate = asyncio.Event()
    made[-1].stop_gate = gate
    now[0] += MCP_CALLER_IDLE_MS / 1000.0 + 1
    reopening = asyncio.create_task(pool.open(_who("ben"), _soon()))
    await asyncio.sleep(0.01)
    gate.set()
    assert not isinstance(await reopening, PoolRefusal)


class _AnswersThenNone(CountingStore):
    """A store that answers its first *answers_first* requests and ``None`` after them."""

    answers_first: int = 1

    async def get(self, request: Any) -> Credential | None:
        if len(self.asked) >= self.answers_first:
            self.asked.append(request)
            return None
        return await super().get(request)


async def test_each_operation_that_joins_an_open_asks_the_store_first(monkeypatch: pytest.MonkeyPatch) -> None:
    ann = _who("ann")

    # A second stat during an open asks once and compares; a call that joined does not ask again at its send.
    server = HeldServer()
    store = CountingStore()
    fs, _ = await _mail(monkeypatch, store, server)
    try:
        first = asyncio.create_task(fs.stat(TOOL, authority=ann))
        await _settled(lambda: fs._mcp.pools["mail"].held() == 1)
        second = asyncio.create_task(fs.stat(TOOL, authority=ann))
        joined = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: len(store.asked) == 3)
        server.release.set()
        assert all(r.success for r in await asyncio.gather(first, second, joined))
        assert len(store.asked) == 3, "the call that joined asked once, at the open, and not again at its send"
        assert len(server.rpc_seen("initialize")) == 1
    finally:
        server.release.set()
        await fs.close()

    # A None answered to one of two concurrent first operations ends the open; the other is a lost connection.
    server = HeldServer()
    store = _AnswersThenNone()
    fs, _ = await _mail(monkeypatch, store, server)
    try:
        pool = fs._mcp.pools["mail"]
        first = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: pool.held() == 1)
        withdrawn = await fs.exec(TOOL, authority=ann)
        assert withdrawn.errors[0].kind == ErrorKind.permission_denied
        server.release.set()
        lost = await first
        assert (lost.exit_code, lost.errors[0].kind) == (126, ErrorKind.backend_unavailable)
        assert lost.errors[0].message.endswith(LOST_DETAIL)
        await _settled(lambda: pool.held() == 0)
        assert pool.live_owner(ann) is None, "the host withdrew the caller, so no connection is kept"
        assert not server.rpc_seen("tools/call") and _deletes(server) == 0, "nothing is sent, no closing request"
    finally:
        server.release.set()
        await fs.close()

    # The caller's own token answered to an operation that joins an open ends the open the same way.
    server = HeldServer()
    store = CountingStore()
    fs, _ = await _mail(monkeypatch, store, server)
    try:
        pool = fs._mcp.pools["mail"]
        first = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: pool.held() == 1)
        with inbound_token(token_for(ann)):
            matched = await fs.exec(TOOL, authority=ann)
        assert matched.errors[0].kind == ErrorKind.unavailable
        server.release.set()
        assert (await first).errors[0].message.endswith(LOST_DETAIL)
        await _settled(lambda: pool.held() == 0)
        assert pool.live_owner(ann) is None and _deletes(server) == 0
    finally:
        server.release.set()
        await fs.close()


async def test_a_callers_instant_after_a_401_doubles_and_resets() -> None:
    now = [100.0]
    store = CountingStore()
    pool, made = _pool(store, owner={"outcome": "refused"}, clock=lambda: now[0])
    ann, ben = _who("ann"), _who("ben")
    for wait in (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0):
        assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
        asked = len(store.asked)
        now[0] += wait - 0.001
        assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
        assert len(store.asked) == asked, "before the caller's instant the store is not asked"
        now[0] += 0.001
    assert _refused(await pool.open(ben, _soon())).detail == CALLER_REFUSED_DETAIL, "ben is not held by ann's instant"
    assert len(store.asked) == 10
    assert pool._entries[_key(ann)].credential is None, "the store was told, and the entry keeps no copy"

    # An open that succeeds resets the caller's backoff; a refused open after it waits 250 ms again.
    pool._make_owner = partial(_made, made)
    assert not isinstance(await pool.open(ann, _soon()), PoolRefusal)
    entry = pool._entries[_key(ann)]
    assert entry.backoff_ms == 250 and entry.instant == 0.0 and entry.credential is None
    made[-1].is_connected = False
    pool._make_owner = lambda carrier: _FakeOwner(carrier, outcome="refused")
    assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
    now[0] += 0.249
    assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
    now[0] += 0.001
    asked = len(store.asked)
    await pool.open(ann, _soon())
    assert len(store.asked) == asked + 1, "the instant after the reset was 250 ms"

    # An entry removed for idleness starts again at 250 ms.
    now[0] += MCP_CALLER_IDLE_MS / 1000.0 + 1
    pool._make_owner = partial(_made, made)
    assert not isinstance(await pool.open(_who("cat"), _soon()), PoolRefusal)
    pool._make_owner = lambda carrier: _FakeOwner(carrier, outcome="refused")
    assert _refused(await pool.open(ann, _soon())).detail == CALLER_REFUSED_DETAIL
    now[0] += 0.25
    asked = len(store.asked)
    await pool.open(ann, _soon())
    assert len(store.asked) == asked + 1


async def test_a_caller_dropped_twice_holds_a_place_for_each_close() -> None:
    pool, made = _pool(CountingStore())
    ann = _who("ann")
    gates = [asyncio.Event(), asyncio.Event()]
    for gate in gates:
        request = CredentialRequest(server="mail", resource=URL, authority=ann)
        entry = pool._start_open(_key(ann), Answered(request, Credential.bearer("tok-ann")))
        assert entry.opening is not None
        await entry.opening
        made[-1].stop_gate = gate
        pool._end_without_closing(_key(ann))
    assert pool.held() == 2, "each close holds its own place until it ends"
    gates[0].set()
    await _settled(lambda: pool.held() == 1)
    gates[1].set()
    await _settled(lambda: pool.held() == 0)


@dataclass(eq=False)
class _SlowToLeave(_FakeOwner):
    """An owner whose open, once cancelled, takes until :attr:`left` is set to leave."""

    left: asyncio.Event | None = None

    async def start(self) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            assert self.left is not None
            await self.left.wait()
            raise


async def test_an_open_ended_by_the_store_holds_its_place_until_it_has_left() -> None:
    left = asyncio.Event()
    pool, _ = _pool(CountingStore())
    pool._make_owner = lambda carrier: _SlowToLeave(carrier, left=left)
    ann = _who("ann")
    opening = asyncio.create_task(pool.open(ann, _soon()))
    await _settled(lambda: pool.held() == 1)
    pool._end_without_closing(_key(ann))
    await asyncio.sleep(0.02)
    assert pool.held() == 1, "the cancelled open still holds its place"
    left.set()
    assert _refused(await opening).detail == LOST_DETAIL
    await _settled(lambda: pool.held() == 0)


@dataclass(eq=False)
class _TurnStore(CountingStore):
    """A store that answers each request a bearer of its own, ``turn-1``, ``turn-2``, and so on."""

    def __post_init__(self) -> None:
        self.turn = 0

    async def get(self, request: Any) -> Credential:
        self.asked.append(request)
        self.turn += 1
        made = Credential.bearer(f"turn-{self.turn}")
        self.answered.append(made)
        return made


class _HeldLists:
    """A ``tools/list`` override that holds until released, then answers 401 to the bearers it is told."""

    def __init__(self, server: RecordingServer) -> None:
        self.release = asyncio.Event()
        self.refuse: set[str] = set()
        self.held = False
        self.inner = server

    async def wait_and_answer(self, request: Any) -> Any:
        self.held = True
        await self.release.wait()
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        return status(401)(request, None) if token in self.refuse else None


class _HoldingServer(RecordingServer):
    """A recording server whose ``tools/list`` requests can be held and refused by a :class:`_HeldLists`."""

    lists: _HeldLists | None = None

    async def handle_async_request(self, request: Any) -> Any:
        lists = self.lists
        if lists is not None and request.method == "POST" and b'"tools/list"' in await request.aread():
            refused = await lists.wait_and_answer(request)
            if refused is not None:
                self.seen.append(SeenRequest("POST", str(request.url), dict(request.headers), "tools/list"))
                return refused
        return await super().handle_async_request(request)


def _list_bearers(server: RecordingServer) -> list[str]:
    return [s.headers.get("authorization", "").removeprefix("Bearer ") for s in server.rpc_seen("tools/list")]


async def test_a_walk_joined_by_a_second_operation_carries_the_first_ones_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _HoldingServer()
    store = _TurnStore()
    fs, _ = await _mail(monkeypatch, store, server, list_floor_ms=0)
    ann = _who("ann")
    try:
        assert (await fs.exec(TOOL, authority=ann)).success
        pool = fs._mcp.pools["mail"]
        lists = server.lists = _HeldLists(server)
        lists.refuse = {"turn-2"}
        first = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: lists.held)
        second = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: len(store.asked) == 3)
        await asyncio.sleep(0.05)
        calls = len(server.rpc_seen("tools/call"))
        lists.release.set()
        started, joined = await first, await second
        assert (started.exit_code, started.errors[0].kind) == (126, ErrorKind.permission_denied)
        assert started.errors[0].message.endswith(CALLER_REFUSED_DETAIL)
        assert (joined.exit_code, joined.errors[0].kind) == (126, ErrorKind.backend_unavailable)
        assert joined.errors[0].message.endswith(LOST_DETAIL), "the joiner is answered a lost connection"
        assert len(server.rpc_seen("tools/call")) == calls, "the joiner sent nothing"
        assert _list_bearers(server)[-1] == "turn-2", "the walk carried its starter's credential, not the joiner's"
        assert "turn-3" not in _list_bearers(server)
        assert [(r.authority, c) for r, c in store.rejected_with] == [(ann, store.answered[1])]
        assert pool.live_owner(ann) is None
        again = await fs.exec(TOOL, authority=ann)
        assert again.errors[0].message.endswith(CALLER_REFUSED_DETAIL) and len(store.asked) == 3
    finally:
        server.lists = None
        await fs.close()

    # A walk nobody started, joined by an exec: no notice, the exec answered a lost connection, no instant.
    server = _HoldingServer()
    store = _TurnStore()
    fs, _ = await _mail(monkeypatch, store, server, list_floor_ms=0)
    try:
        assert (await fs.exec(TOOL, authority=ann)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ann)
        assert owner is not None
        lists = server.lists = _HeldLists(server)
        lists.refuse = {"turn-1"}
        owner.maybe_refresh()
        await _settled(lambda: lists.held)
        joiner = asyncio.create_task(fs.exec(TOOL, authority=ann))
        await _settled(lambda: len(store.asked) == 2)
        await asyncio.sleep(0.05)
        lists.release.set()
        joined = await joiner
        assert joined.errors[0].message.endswith(LOST_DETAIL)
        assert _list_bearers(server)[-1] == "turn-1", "carried the credential last handed the connection"
        assert store.rejected_with == []
        server.lists = None
        assert (await fs.exec(TOOL, authority=ann)).success, "no instant: the next operation asks and opens"
        assert len(server.rpc_seen("initialize")) == 2
    finally:
        server.lists = None
        await fs.close()

    # A starter whose deadline passed before its walk's 401: no notice, no instant, no entry kept.
    server = _HoldingServer()
    store = _TurnStore()
    fs, _ = await _mail(monkeypatch, store, server, list_floor_ms=0)
    try:
        assert (await fs.exec(TOOL, authority=ann)).success
        lists = server.lists = _HeldLists(server)
        lists.refuse = {"turn-2"}
        monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 150)
        timed_out = await fs.exec(TOOL, authority=ann)
        assert (timed_out.exit_code, timed_out.errors[0].kind) == (124, ErrorKind.timeout)
        lists.release.set()
        pool = fs._mcp.pools["mail"]
        await _settled(lambda: pool.live_owner(ann) is None)
        server.lists = None
        monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 30_000)
        assert (await fs.exec(TOOL, authority=ann)).success, "the next operation asks the store at once and opens"
        assert store.rejected_with == []
    finally:
        server.lists = None
        await fs.close()


async def _lists_bytes(monkeypatch: pytest.MonkeyPatch, server: RecordingServer) -> int:
    """The bytes one caller's lists take on *server*, read from a pool that holds that caller's snapshot alone."""
    fs, _ = await _mail(monkeypatch, CountingStore(), server)
    try:
        assert (await fs.stat("/mcp/mail/tools", authority=_who("ann"))).success
        return fs._mcp.pools["mail"].shelf.held_bytes
    finally:
        await fs.close()


async def test_equal_snapshots_are_one_object_and_the_bytes_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, server = await _mail(monkeypatch, CountingStore())
    try:
        callers = [_who(f"c{n:03d}") for n in range(100)]
        assert all(s.success for s in await asyncio.gather(*(fs.stat(TOOL, authority=w) for w in callers)))
        pool = fs._mcp.pools["mail"]
        owners = [pool.live_owner(w) for w in callers]
        assert len({id(owner.snapshot) for owner in owners if owner is not None}) == 1, "one object for all"
        assert pool.shelf.held_bytes == await _lists_bytes(monkeypatch, RecordingServer())
    finally:
        await fs.close()

    # Distinct lists past the bound close the idle last holder first, and with none to close are refused.
    probe = RecordingServer()
    list_by_caller(probe)
    size = await _lists_bytes(monkeypatch, probe)
    monkeypatch.setattr(pool_module, "MCP_POOL_SNAPSHOTS", 2)
    server = RecordingServer()
    list_by_caller(server)
    fs, _ = await _mail(monkeypatch, CountingStore(), server, catalogue_bytes=size + size // 4)
    try:
        pool = fs._mcp.pools["mail"]
        ann, ben, cat, dan = (_who(n) for n in ("ann", "ben", "cat", "dan"))
        assert (await fs.stat("/mcp/mail/tools/t-ann", authority=ann)).success
        assert (await fs.stat("/mcp/mail/tools/t-ben", authority=ben)).success
        assert pool.shelf.held_bytes == 2 * size
        assert (await fs.stat("/mcp/mail/tools/t-cat", authority=cat)).success
        assert pool.live_owner(ann) is None, "the idle last holder, idle longest, was closed for the bytes"
        assert pool.live_owner(ben) is not None and pool.shelf.held_bytes == 2 * size
        with pool.using(ben), pool.using(cat):
            refused = await fs.stat("/mcp/mail/tools/t-dan", authority=dan)
        assert refused.errors[0].kind == ErrorKind.backend_unavailable
        assert refused.errors[0].message.endswith(TOO_LARGE_DETAIL)
        assert pool.live_owner(dan) is None and pool.shelf.held_bytes == 2 * size
    finally:
        await fs.close()

    # A snapshot that closing every idle last holder could not make room for closes none of them.
    fs, _ = await _mail(monkeypatch, CountingStore(), server, catalogue_bytes=size + size // 4)
    try:
        pool = fs._mcp.pools["mail"]
        ann, ben = _who("ann"), _who("ben")
        assert (await fs.stat("/mcp/mail/tools/t-ann", authority=ann)).success
        assert (await fs.stat("/mcp/mail/tools/t-ben", authority=ben)).success
        assert pool.shelf.publish(object(), "lists-too-large", _empty_snapshot(), 3 * size) is None
        assert pool.live_owner(ann) is not None and pool.live_owner(ben) is not None
        assert pool.shelf.held_bytes == 2 * size
    finally:
        await fs.close()


async def test_only_a_last_holder_is_closed_for_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    size = await _lists_bytes(monkeypatch, RecordingServer())
    built: list[object] = []
    real_build = owner_module.build_snapshot

    def _spied(*args: Any, **kwargs: Any) -> Any:
        built.append(kwargs.get("tools"))
        return real_build(*args, **kwargs)

    monkeypatch.setattr(owner_module, "build_snapshot", _spied)
    monkeypatch.setattr(pool_module, "MCP_POOL_SNAPSHOTS", 1)
    server = RecordingServer()
    fs, _ = await _mail(monkeypatch, CountingStore(), server, catalogue_bytes=size + size // 2)
    try:
        pool = fs._mcp.pools["mail"]
        sharers = [_who(n) for n in ("ann", "ben", "cat")]
        for who in sharers:
            assert (await fs.stat(TOOL, authority=who)).success
        assert len(built) == 1, "a walk whose lists match a held snapshot builds no manual"

        # Every caller shares the one snapshot, so none is a last holder: a distinct walk closes none.
        list_by_caller(server)
        refused = await fs.stat("/mcp/mail/tools/t-dan", authority=_who("dan"))
        assert refused.errors[0].message.endswith(TOO_LARGE_DETAIL)
        assert all(pool.live_owner(who) is not None for who in sharers)

        # Two walks that end together publish at most the room there is.
        for who in sharers:
            pool._end_without_closing(_key(who))
        await _settled(lambda: pool.shelf.held_bytes == 0)
        both = await asyncio.gather(
            fs.stat("/mcp/mail/tools/t-eve", authority=_who("eve")),
            fs.stat("/mcp/mail/tools/t-fay", authority=_who("fay")),
        )
        assert any(run.success for run in both)
        assert pool.shelf.held_bytes <= size + size // 2, "the bytes held never pass the bound"
    finally:
        await fs.close()

    # A call whose due walk reads lists that do not fit is answered so, and keeps the snapshot it held.
    server = RecordingServer()
    fs, _ = await _mail(monkeypatch, CountingStore(), server, catalogue_bytes=size + size // 2, list_floor_ms=0)
    try:
        ann, ben = _who("ann"), _who("ben")
        assert (await fs.stat(TOOL, authority=ann)).success and (await fs.stat(TOOL, authority=ben)).success
        list_by_caller(server)
        called = await fs.exec(TOOL, authority=ann)
        assert (called.exit_code, called.errors[0].kind) == (126, ErrorKind.backend_unavailable)
        assert called.errors[0].message.endswith(TOO_LARGE_DETAIL)
        assert server.rpc_seen("tools/call") == []
        assert fs._mcp.pools["mail"].shelf.held_bytes == size
    finally:
        await fs.close()

    # The check of the bytes and the taking of the snapshot are one step: the second walk finds no room left.
    shelf = SnapshotShelf(10)
    first, second, equal = (_empty_snapshot() for _ in range(3))
    assert shelf.publish("a", "lists-x", first, 6) is first
    assert shelf.publish("b", "lists-y", second, 6) is None
    assert shelf.publish("b", "lists-x", equal, 6) is first, "equal lists publish the object held"
    assert shelf.publish("b", "lists-x", equal, 6) is first, "a holder walking the same lists again holds them once"
    shelf.release("a")
    assert shelf.holds_alone("b") and shelf.held_bytes == 6
    assert shelf.held_bytes == 6


async def test_a_walk_that_ends_after_its_connection_was_dropped_holds_no_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = RecordingServer()
    fs, _ = await _mail(monkeypatch, CountingStore(), server, list_floor_ms=0)
    ann = _who("ann")
    try:
        assert (await fs.stat(TOOL, authority=ann)).success
        pool = fs._mcp.pools["mail"]
        owner = pool.live_owner(ann)
        assert owner is not None
        await _settled(lambda: not owner.is_walking)
        building, gate = asyncio.Event(), asyncio.Event()

        async def _held_build(work: Any, _deadline: Deadline) -> Any:
            if getattr(work, "func", None) is owner_module.build_snapshot:
                building.set()
                await gate.wait()
            return work()

        # A walk nobody waits on is held at its build, which runs off the loop.
        monkeypatch.setattr(owner_module, "MCP_SNAPSHOT_OFFLOAD_BYTES", 0)
        monkeypatch.setattr(owner, "_offloaded", _held_build)
        list_by_caller(server)
        owner.maybe_refresh()
        await asyncio.wait_for(building.wait(), 5)
        # The build ends, and the connection is dropped before anything else of the owner runs.
        gate.set()
        pool._drop(_key(ann), pool._entries[_key(ann)], closing_request=True)
        await _settled(lambda: pool.held() == 0)
        assert owner.is_done
        assert pool.shelf.held_bytes == 0 and not pool.shelf.holds_alone(owner)
    finally:
        await fs.close()


def _empty_snapshot() -> ServerSnapshot:
    return build_snapshot(server="mail", tools=[], resources=[], templates=[], prompts=[], taken_at=0.0, min_ttl_ms=0)
