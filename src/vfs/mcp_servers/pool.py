"""The connections of a server that acts as its caller: one for each caller, bounded, and opened on demand.

A server connected with a credential store holds one connection for each
caller, at most ``MCP_CALLER_CONNECTIONS`` of them; one no operation has used
for ``MCP_CALLER_IDLE_MS`` is closed by the next operation that looks. One
connection's carrier keeps at most ``MCP_LIVE_CREDENTIALS`` credentials. A
server's connections share their snapshots on a :class:`SnapshotShelf`: equal
lists are one object, and the distinct ones together hold at most
``MCP_POOL_SNAPSHOTS`` times the server's ``catalogue_bytes``. The figures rest
on no measurement.

A caller is its actor and the subjects it acts for, each by name and kind, and
a caller with no name is refused before the host's store is asked. The store is
asked on the caller's own task, under the operation's deadline, holding no
lock and no place; its answer is compared with the token the caller presented
to vfs before anything is sent. :class:`CallerPool` makes room, shares one open
among a caller's concurrent first operations, and runs each open in a task of
its own, in an empty context, so it outlives the call that caused it.

The token a served request's caller presented to vfs is never a credential vfs
sends: :func:`forwards_inbound_token` compares a credential with it, and says
so in one record that names the server and nothing else.

This module is not public.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import logging
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Generic, NamedTuple, Protocol, TypeVar

from vfs.credentials import Credential, CredentialRequest, inbound_credential, resource_of
from vfs.deadline import Deadline
from vfs.mcp_servers.carrier import MCP_LIVE_CREDENTIALS, Carrier
from vfs.mcp_servers.snapshot import MCP_CATALOGUE_BYTES
from vfs.result_errors import ErrorKind

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from vfs.authority import Authority
    from vfs.mcp_servers.snapshot import ServerSnapshot

_log: Final = logging.getLogger(__name__)

MCP_CALLER_CONNECTIONS: Final = 1_024
MCP_CALLER_IDLE_MS: Final = 3_600_000
MCP_POOL_SNAPSHOTS: Final = 16

# The fixed words of a call or a read refused because the server's credential is the caller's own token.
INBOUND_TOKEN_DETAIL: Final = "this server's credential is the token the caller sent, and it is not forwarded"
# The fixed words of each refusal the pool answers before anything is sent.
NAMELESS_DETAIL: Final = "this server acts as a named caller"
NO_CREDENTIAL_DETAIL: Final = "the host holds no credential for this caller on this server"
STORE_FAILED_DETAIL: Final = "the host's credential store failed"
STORE_TIMEOUT_DETAIL: Final = "the host's credential store did not answer in time"
CALLER_REFUSED_DETAIL: Final = "the server refused this caller's credential"
UNREACHABLE_DETAIL: Final = "the server could not be reached"
LOST_DETAIL: Final = "the server is disconnected"
OPEN_TIMEOUT_DETAIL: Final = "the connection to the server was not ready in time"
TOO_LARGE_DETAIL: Final = "this server's lists are too large to hold for another caller"

# The owner's own backoff, which a server's failed opens and a caller's refused credential follow.
_BACKOFF_INITIAL_MS: Final = 250
_BACKOFF_MAX_MS: Final = 30_000


class CallerKey(NamedTuple):
    """Whose connection a connection is: the actor and each subject, by name and kind, subjects in order."""

    actor: tuple[str, str]
    subjects: tuple[tuple[str, str], ...]


class PoolRefusal(NamedTuple):
    """An operation the pool answered before anything was sent: its kind, its exit status and its words."""

    kind: ErrorKind
    exit_code: int
    detail: str


class Answered(NamedTuple):
    """The store's answer for one operation, beside the request it was asked with, the same objects."""

    request: CredentialRequest
    credential: Credential


class PooledOwner(Protocol):
    """What the pool needs of one caller's connection; :class:`~vfs.mcp_servers.owner.ServerOwner` is one."""

    @property
    def carrier(self) -> Carrier | None: ...

    @property
    def credential_refused(self) -> bool: ...

    @property
    def lists_too_large(self) -> bool: ...

    @property
    def has_snapshot(self) -> bool: ...

    @property
    def snapshot(self) -> ServerSnapshot: ...

    @property
    def is_connected(self) -> bool: ...

    async def start(self) -> None: ...

    def signal_stop(self) -> None: ...

    async def stop(self, *, timeout: float | None) -> None: ...


_O = TypeVar("_O", bound=PooledOwner)


# ---------------------------------------------------------------------------
# The caller
# ---------------------------------------------------------------------------


def caller_key(who: Authority) -> CallerKey | None:
    """The caller key of *who*, or ``None`` for a caller with no name, which no per-caller server serves."""
    if who.is_anonymous:
        return None
    subjects = tuple(sorted((str.__str__(p.sub), str.__str__(p.kind)) for p in who.subjects))
    return CallerKey((str.__str__(who.actor.sub), str.__str__(who.actor.kind)), subjects)


# ---------------------------------------------------------------------------
# The token a caller sent
# ---------------------------------------------------------------------------


def is_inbound_token(credential: Credential) -> bool:
    """Whether *credential* is the token the current served request's caller presented, with nothing logged.

    From Python and over standard streams no request holds a token, and the answer is ``False``.
    """
    inbound = inbound_credential()
    return inbound is not None and credential.same_as(inbound)


def forwards_inbound_token(server: str, credential: Credential) -> bool:
    """Whether *credential* is the token the current served request's caller presented, logged once if so."""
    if not is_inbound_token(credential):
        return False
    _log.warning("mcp server %s: its credential is the token the caller sent, and it is not forwarded", server)
    return True


# ---------------------------------------------------------------------------
# The shared snapshots
# ---------------------------------------------------------------------------


@dataclass(eq=False, slots=True)
class _Shelved:
    """One distinct snapshot on a shelf: its bytes and how many connections hold it."""

    snapshot: ServerSnapshot
    size: int
    holders: int = 0


class SnapshotShelf:
    """The distinct snapshots of one server's connections: equal lists are one object, and the bytes are bounded.

    A snapshot is keyed by the digest of the lists it was built from. :meth:`publish`
    checks the bytes and takes the snapshot in one step with no await, so two walks
    that end together cannot each take the last room. Where a snapshot does not fit,
    *make_room* is handed a count of the bytes still missing and the publishing
    holder, and closes what it may.
    """

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._held: dict[str, _Shelved] = {}
        self._by_holder: dict[object, str] = {}
        self._bytes = 0
        self.make_room: Callable[[Callable[[], int], object], None] | None = None

    @property
    def held_bytes(self) -> int:
        """The bytes of every distinct snapshot held now."""
        return self._bytes

    def find(self, digest: str) -> ServerSnapshot | None:
        """The snapshot held for lists of *digest*, or ``None``."""
        shelved = self._held.get(digest)
        return shelved.snapshot if shelved is not None else None

    def holds_alone(self, holder: object) -> bool:
        """Whether *holder* is the last holder of the snapshot it holds."""
        digest = self._by_holder.get(holder)
        return digest is not None and self._held[digest].holders == 1

    def alone_bytes(self, holder: object) -> int:
        """The bytes letting *holder* go would free: its snapshot's where it is the last holder, else none."""
        return self._held[self._by_holder[holder]].size if self.holds_alone(holder) else 0

    def publish(self, holder: object, digest: str, snapshot: ServerSnapshot, size: int) -> ServerSnapshot | None:
        """Hold *snapshot* for *holder*, or the equal one held already; ``None`` where its bytes do not fit."""
        shelved = self._held.get(digest)
        if shelved is not None and self._by_holder.get(holder) == digest:
            return shelved.snapshot
        if shelved is None:
            freed = self.alone_bytes(holder)

            def short() -> int:
                return self._bytes - freed + size - self._limit

            if short() > 0 and self.make_room is not None:
                self.make_room(short, holder)
            if short() > 0:
                return None
        self.release(holder)
        if shelved is None:
            shelved = self._held[digest] = _Shelved(snapshot, size)
            self._bytes += size
        shelved.holders += 1
        self._by_holder[holder] = digest
        return shelved.snapshot

    def release(self, holder: object) -> None:
        """*holder* holds no snapshot any more; a snapshot no one holds is dropped."""
        digest = self._by_holder.pop(holder, None)
        if digest is None:
            return
        shelved = self._held[digest]
        shelved.holders -= 1
        if shelved.holders == 0:
            del self._held[digest]
            self._bytes -= shelved.size


# ---------------------------------------------------------------------------
# The pool
# ---------------------------------------------------------------------------


@dataclass(eq=False, slots=True)
class _Entry(Generic[_O]):
    """One caller's place in a pool: its owner, its open, its count of operations in use, and its instant.

    An entry with no owner and an instant ahead is a caller the server refused; it holds no connection
    and counts toward the size until its instant passes and it opens again or is closed for room.
    """

    key: CallerKey
    last_used: float
    owner: _O | None = None
    opening: asyncio.Task[str] | None = None
    uses: int = 0
    instant: float = 0.0
    backoff_ms: int = _BACKOFF_INITIAL_MS
    starter_waiting: bool = False
    request: CredentialRequest | None = field(default=None, repr=False)
    # Kept from the open's start until it succeeds or the store is told it was refused.
    credential: Credential | None = field(default=None, repr=False)

    def is_live(self) -> bool:
        """Whether the caller holds an open client and a snapshot, and no open is in progress."""
        owner = self.owner
        return self.opening is None and owner is not None and owner.is_connected and owner.has_snapshot


class CallerPool(Generic[_O]):
    """The connections of one server that acts as its caller, one an owner for each caller key.

    *make_owner* builds an unstarted owner around a carrier. *clock* answers
    seconds on the clock the deadlines read, so a test can hand one
    in. The pool's bookkeeping is done between awaits; the store and an open
    are awaited holding nothing.
    """

    def __init__(
        self,
        name: str,
        url: str,
        store: Any,
        *,
        size: int = MCP_CALLER_CONNECTIONS,
        make_owner: Callable[[Carrier], _O],
        close_timeout: float,
        catalogue_bytes: int = MCP_CATALOGUE_BYTES,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._name = name
        self._url = url
        self._resource = resource_of(url)
        self._store = store
        self._size = size
        self._make_owner = make_owner
        self._close_timeout = close_timeout
        self._clock = _now if clock is None else clock
        self._entries: dict[CallerKey, _Entry[_O]] = {}
        self._closing: dict[CallerKey, list[asyncio.Task[None]]] = {}
        # Each dropped connection until it has ended, which may be after its close gave its place back.
        self._leaving: set[asyncio.Task[None]] = set()
        self._room = asyncio.Event()
        self._server_at = 0.0
        self._server_backoff_ms = _BACKOFF_INITIAL_MS
        self._server_failed = False
        self._stopped = False
        self._stop_task: asyncio.Task[None] | None = None
        self._left_task: asyncio.Task[None] | None = None
        self.shelf = SnapshotShelf(MCP_POOL_SNAPSHOTS * catalogue_bytes)
        self.shelf.make_room = self._close_for_bytes

    @property
    def name(self) -> str:
        """The name the host gave the server."""
        return self._name

    @property
    def size(self) -> int:
        """The most connections this server holds, closing ones counted."""
        return self._size

    def held(self) -> int:
        """The connections the server holds now: live, opening, refused and closing ones."""
        return len(self._entries) + sum(len(tasks) for tasks in self._closing.values())

    def live_owner(self, who: Authority) -> _O | None:
        """The owner of *who*'s live connection, or ``None`` where it holds none."""
        key = caller_key(who)
        entry = self._entries.get(key) if key is not None else None
        return entry.owner if entry is not None and entry.is_live() else None

    @contextlib.contextmanager
    def using(self, who: Authority) -> Generator[None]:
        """Count *who*'s connection in use for the block, so it is closed for no room and no idleness."""
        key = caller_key(who)
        entry = self._entries.get(key) if key is not None else None
        if entry is None:
            yield
            return
        entry.uses += 1
        try:
            yield
        finally:
            self._release(entry)

    async def credential(self, who: Authority, deadline: Deadline) -> Answered | PoolRefusal:
        """Ask the host's store for *who*'s credential and compare it with the caller's own token.

        Before the caller's instant after a refused credential, it is refused with nothing asked.
        """
        key = caller_key(who)
        if key is None:
            return PoolRefusal(ErrorKind.unauthenticated, 126, NAMELESS_DETAIL)
        if self._held_off(key):
            return PoolRefusal(ErrorKind.permission_denied, 126, CALLER_REFUSED_DETAIL)
        answer = await self._ask(who, deadline)
        if isinstance(answer, PoolRefusal):
            if answer.kind is ErrorKind.permission_denied:
                self._end_without_closing(key)
            return answer
        if forwards_inbound_token(self._name, answer.credential):
            entry = self._entries.get(key)
            carrier = entry.owner.carrier if entry is not None and entry.owner is not None else None
            if carrier is not None and carrier.last.same_as(answer.credential):
                self._end_without_closing(key)
            return PoolRefusal(ErrorKind.unavailable, 126, STORE_FAILED_DETAIL)
        return answer

    async def open(self, who: Authority, deadline: Deadline) -> tuple[_O, Answered] | PoolRefusal:
        """Open, or join the open of, *who*'s connection under *deadline*, and answer its live owner.

        The order is: the caller's shape; the caller's instant after a refused credential and the
        server's after a failed open; the store; the comparison; room; the open, started or joined.
        The pool is read again after each wait, so a pool stopped meanwhile opens nothing, and a
        connection another operation of the caller opened meanwhile is used or joined.
        The credential the store answered is returned beside the owner, so the operation does not
        ask again. A caller whose deadline passes is answered ``vfs.timeout`` and the open goes on.
        """
        key = caller_key(who)
        if key is None:
            return PoolRefusal(ErrorKind.unauthenticated, 126, NAMELESS_DETAIL)
        if self._stopped:
            return PoolRefusal(ErrorKind.backend_unavailable, 126, LOST_DETAIL)
        self._close_idle()
        closing = self._closing.get(key)
        if closing and not await _wait(closing, deadline):
            return PoolRefusal(ErrorKind.timeout, 124, OPEN_TIMEOUT_DETAIL)
        self._drop_broken(key)
        refusal = self._refusal_before_open(key)
        if refusal is not None:
            return refusal
        answered = await self.credential(who, deadline)
        if isinstance(answered, PoolRefusal):
            return answered
        while True:
            # Other operations ran while the store or room was awaited, so the pool is read again here.
            if self._stopped:
                return PoolRefusal(ErrorKind.backend_unavailable, 126, LOST_DETAIL)
            self._drop_broken(key)
            entry = self._entries.get(key)
            if entry is not None and entry.is_live():
                assert entry.owner is not None
                return entry.owner, answered
            if entry is not None and entry.opening is not None:
                return await self._await_open(entry, answered, deadline, starter=False)
            refusal = self._refusal_before_open(key)
            if refusal is not None:
                return refusal
            # A refused caller's own entry holds a place already, and its open takes no other.
            if entry is not None or self.held() < self._size:
                return await self._await_open(self._start_open(key, answered), answered, deadline, starter=True)
            if not await self._make_room(deadline):
                return PoolRefusal(ErrorKind.timeout, 124, OPEN_TIMEOUT_DETAIL)

    async def refused(self, who: Authority, owner: _O, answered: Answered, deadline: Deadline) -> None:
        """The server answered 401 to *answered*'s credential, sent by an operation of *who* that waits, over *owner*.

        The caller's connection is ended with no closing request and its snapshot dropped; its entry is
        kept with an instant of its own, before which its operations are refused with nothing asked or
        sent; and the store is told once, on the operation's task, under *deadline*.
        """
        key = caller_key(who)
        entry = self._entries.get(key) if key is not None else None
        if entry is not None and entry.owner is owner and entry.opening is None:
            entry.owner = None
            self._hold_off(entry)
            self._end_owner(entry.key, owner, None, closing_request=False)
        await self._tell_rejected(answered.request, answered.credential, deadline)

    def signal_stop(self) -> None:
        """Signal every connection of the server to end at once, and wake each open that waits for room."""
        self._stopped = True
        self._room.set()
        for entry in self._entries.values():
            if entry.owner is not None:
                entry.owner.signal_stop()
            if entry.opening is not None:
                entry.opening.cancel()

    async def stop(self, *, timeout: float) -> None:
        """End every connection of the server together and join them all within *timeout* seconds.

        A stop that raised ``TimeoutError`` goes on, and a later one waits for what still runs. A
        connection dropped before the stop is waited for no longer than the bound of its own close.
        """
        stopping, _ = self._begin_stop()
        await asyncio.wait_for(asyncio.shield(stopping), timeout=timeout)

    async def close(self, *, timeout: float) -> None:
        """End every connection as :meth:`stop` does, and join within *timeout* seconds each dropped before it too."""
        _, leaving = self._begin_stop()
        await asyncio.wait_for(asyncio.shield(leaving), timeout=timeout)

    @property
    def is_done(self) -> bool:
        """Whether :meth:`stop` has ended."""
        return self._stop_task is not None and self._stop_task.done()

    @property
    def has_left(self) -> bool:
        """Whether every connection of a stopped server has ended, each dropped before the stop included."""
        return self._left_task is not None and self._left_task.done()

    def add_done_callback(self, callback: Callable[[asyncio.Task[None]], None]) -> None:
        """Attach *callback* to the end of :meth:`stop`."""
        if self._stop_task is not None:
            self._stop_task.add_done_callback(callback)

    def add_left_callback(self, callback: Callable[[asyncio.Task[None]], None]) -> None:
        """Attach *callback* to the end of the server's last connection."""
        if self._left_task is not None:
            self._left_task.add_done_callback(callback)

    # -------------------------------------------------------------------
    # Internal: the store, room, the open and the close
    # -------------------------------------------------------------------

    async def _ask(self, who: Authority, deadline: Deadline) -> Answered | PoolRefusal:
        request = CredentialRequest(server=self._name, resource=self._resource, authority=who)
        try:
            async with asyncio.timeout(deadline.remaining()) as scope:
                answer = await self._store.get(request)
        except TimeoutError as exc:
            if scope.expired():
                return PoolRefusal(ErrorKind.timeout, 124, STORE_TIMEOUT_DETAIL)
            return self._store_failed(type(exc))
        except Exception as exc:
            return self._store_failed(type(exc))
        if answer is None:
            return PoolRefusal(ErrorKind.permission_denied, 126, NO_CREDENTIAL_DETAIL)
        if not isinstance(answer, Credential):
            return self._store_failed(type(answer))
        return Answered(request, answer)

    def _store_failed(self, kind: type) -> PoolRefusal:
        _log.warning("mcp server %s: the host's credential store failed with %s", self._name, kind.__name__)
        return PoolRefusal(ErrorKind.unavailable, 126, STORE_FAILED_DETAIL)

    def _refusal_before_open(self, key: CallerKey) -> PoolRefusal | None:
        """Why no open for *key* may start now: its instant is ahead, or the server failed and is not due again."""
        if self._held_off(key):
            return PoolRefusal(ErrorKind.permission_denied, 126, CALLER_REFUSED_DETAIL)
        if self._clock() < self._server_at or (self._server_failed and self._any_opening(other_than=key)):
            return PoolRefusal(ErrorKind.backend_unavailable, 126, UNREACHABLE_DETAIL)
        return None

    def _drop_broken(self, key: CallerKey) -> None:
        """End *key*'s connection where it has broken and nothing is opening it again."""
        entry = self._entries.get(key)
        if entry is not None and entry.owner is not None and entry.opening is None and not entry.is_live():
            self._drop(key, entry, closing_request=False)

    async def _make_room(self, deadline: Deadline) -> bool:
        """Close the connection idle longest, or wait for a place to come free; ``False`` at the deadline.

        A place that came free may be taken before the caller runs, so the caller counts again.
        """
        # A close in progress already makes room; another victim is taken only when none would.
        if len(self._entries) >= self._size:
            victim = min(
                (e for e in self._entries.values() if e.uses == 0 and e.opening is None),
                key=lambda e: e.last_used,
                default=None,
            )
            if victim is not None:
                self._drop(victim.key, victim, closing_request=True)
                return True
        self._room.clear()
        try:
            async with asyncio.timeout(deadline.remaining()):
                await self._room.wait()
        except TimeoutError:
            return False
        return True

    def _close_for_bytes(self, short: Callable[[], int], publisher: object) -> None:
        """Close connections not in use that are each the last holder of their snapshot, idle longest first.

        None is closed where closing all of them would still leave *short* bytes missing.
        """
        closable = [
            entry
            for entry in sorted(self._entries.values(), key=lambda e: e.last_used)
            if entry.uses == 0
            and entry.opening is None
            and entry.owner is not None
            and entry.owner is not publisher
            and self.shelf.holds_alone(entry.owner)
        ]
        if sum(self.shelf.alone_bytes(entry.owner) for entry in closable) < short():
            return
        for entry in closable:
            if short() <= 0:
                return
            self._drop(entry.key, entry, closing_request=True)

    def _close_idle(self) -> None:
        idle_before = self._clock() - MCP_CALLER_IDLE_MS / 1000.0
        for key, entry in list(self._entries.items()):
            if entry.uses == 0 and entry.opening is None and entry.last_used <= idle_before:
                self._drop(key, entry, closing_request=True)

    def _any_opening(self, *, other_than: CallerKey) -> bool:
        return any(e.opening is not None for k, e in self._entries.items() if k != other_than)

    def _start_open(self, key: CallerKey, answered: Answered) -> _Entry[_O]:
        entry = self._entries.get(key)
        if entry is None:
            entry = _Entry[_O](key, last_used=self._clock())
            self._entries[key] = entry
        owner = self._make_owner(Carrier(self._url, answered.credential))
        entry.owner = owner
        entry.request = answered.request
        entry.credential = answered.credential
        entry.starter_waiting = True
        # An empty context, so the owner inherits no call id, no deadline and no token of this call.
        entry.opening = asyncio.get_running_loop().create_task(
            self._run_open(entry, owner), name=f"vfs-mcp-open-{self._name}", context=contextvars.Context()
        )
        return entry

    async def _run_open(self, entry: _Entry[_O], owner: _O) -> str:
        began = self._clock()
        try:
            await owner.start()
        except asyncio.CancelledError:
            entry.opening = None
            raise
        except Exception:
            entry.opening = None
            entry.owner = None
            self.shelf.release(owner)
            if owner.lists_too_large:
                self._forget(entry)
                return "too_large"
            if owner.credential_refused:
                if entry.starter_waiting:
                    self._hold_off(entry)
                    return "refused"
                self._forget(entry)
                return "refused_unseen"
            # Opens that ran beside one that has failed already are the same failure, and lengthen no wait.
            if began >= self._server_at:
                self._server_at = self._clock() + self._server_backoff_ms / 1000.0
                self._server_backoff_ms = min(self._server_backoff_ms * 2, _BACKOFF_MAX_MS)
                self._server_failed = True
            self._forget(entry)
            return "failed"
        entry.opening = None
        entry.credential = None
        entry.backoff_ms = _BACKOFF_INITIAL_MS
        entry.instant = 0.0
        self._server_backoff_ms = _BACKOFF_INITIAL_MS
        self._server_failed = False
        self._server_at = 0.0
        return "ok"

    async def _await_open(
        self, entry: _Entry[_O], answered: Answered, deadline: Deadline, *, starter: bool
    ) -> tuple[_O, Answered] | PoolRefusal:
        opening, task = entry.opening, asyncio.current_task()
        assert opening is not None and task is not None
        cancels_before = task.cancelling()
        entry.uses += 1
        try:
            try:
                async with asyncio.timeout(deadline.remaining()):
                    outcome = await asyncio.shield(opening)
            except TimeoutError:
                if starter:
                    entry.starter_waiting = False
                return PoolRefusal(ErrorKind.timeout, 124, OPEN_TIMEOUT_DETAIL)
            except asyncio.CancelledError:
                if starter:
                    entry.starter_waiting = False
                # The open's own cancellation is a lost connection; a request to end this operation is not.
                if opening.cancelled() and task.cancelling() == cancels_before:
                    return PoolRefusal(ErrorKind.backend_unavailable, 126, LOST_DETAIL)
                raise
        finally:
            self._release(entry)
        if outcome == "ok" and entry.is_live():
            assert entry.owner is not None
            return entry.owner, answered
        if outcome == "refused" and starter:
            request, refused_credential = entry.request, entry.credential
            entry.credential = None
            assert request is not None and refused_credential is not None
            await self._tell_rejected(request, refused_credential, deadline)
            return PoolRefusal(ErrorKind.permission_denied, 126, CALLER_REFUSED_DETAIL)
        if outcome == "failed":
            return PoolRefusal(ErrorKind.backend_unavailable, 126, UNREACHABLE_DETAIL)
        if outcome == "too_large":
            return PoolRefusal(ErrorKind.backend_unavailable, 126, TOO_LARGE_DETAIL)
        return PoolRefusal(ErrorKind.backend_unavailable, 126, LOST_DETAIL)

    def _held_off(self, key: CallerKey) -> bool:
        """Whether *key*'s caller was refused and its instant is still ahead."""
        entry = self._entries.get(key)
        return entry is not None and entry.owner is None and entry.opening is None and self._clock() < entry.instant

    def _hold_off(self, entry: _Entry[_O]) -> None:
        """Set the caller's instant after a refused credential, and double its backoff to the owner's bound."""
        entry.instant = self._clock() + entry.backoff_ms / 1000.0
        entry.backoff_ms = min(entry.backoff_ms * 2, _BACKOFF_MAX_MS)

    async def _tell_rejected(self, request: CredentialRequest, credential: Credential, deadline: Deadline) -> None:
        rejected = getattr(self._store, "rejected", None)
        if rejected is None or not inspect.iscoroutinefunction(rejected):
            return
        try:
            async with asyncio.timeout(deadline.remaining()):
                await rejected(request, credential)
        except TimeoutError:
            return
        except Exception as exc:
            _log.warning("mcp server %s: the host's credential store failed with %s", self._name, type(exc).__name__)

    def _release(self, entry: _Entry[_O]) -> None:
        entry.uses -= 1
        entry.last_used = self._clock()
        self._room.set()

    def _forget(self, entry: _Entry[_O]) -> None:
        if self._entries.get(entry.key) is entry:
            del self._entries[entry.key]
        self._room.set()

    def _end_without_closing(self, key: CallerKey) -> None:
        entry = self._entries.get(key)
        if entry is not None:
            self._drop(key, entry, closing_request=False)

    def _drop(self, key: CallerKey, entry: _Entry[_O], *, closing_request: bool) -> None:
        """Remove *entry* and end its connection; with no closing request its carrier stops the DELETE."""
        del self._entries[key]
        owner, opening = entry.owner, entry.opening
        if owner is None:
            self._room.set()
            return
        self._end_owner(key, owner, opening, closing_request=closing_request)

    def _end_owner(
        self, key: CallerKey, owner: _O, opening: asyncio.Task[str] | None, *, closing_request: bool
    ) -> None:
        """End *owner*'s connection in a close task that holds the caller's place until it has left or is overdue.

        The owner is told to stop at once, so a walk of it that ends later publishes nothing on the shelf.
        """
        self.shelf.release(owner)
        owner.signal_stop()
        if not closing_request and owner.carrier is not None:
            owner.carrier.stop()
        # An open in progress is cancelled; its waiters are then answered a lost connection.
        if opening is not None:
            opening.cancel()
        loop = asyncio.get_running_loop()
        leaving = loop.create_task(self._leave(owner, opening), context=contextvars.Context())
        self._leaving.add(leaving)
        leaving.add_done_callback(self._leaving.discard)
        task = loop.create_task(self._close(leaving), context=contextvars.Context())
        self._closing.setdefault(key, []).append(task)
        task.add_done_callback(partial(self._closed, key))

    def _closed(self, key: CallerKey, task: asyncio.Task[None]) -> None:
        tasks = self._closing[key]
        tasks.remove(task)
        if not tasks:
            del self._closing[key]
        self._room.set()

    async def _leave(self, owner: _O, opening: asyncio.Task[str] | None) -> None:
        """End *owner*'s connection, however long it takes."""
        if opening is not None:
            await asyncio.gather(opening, return_exceptions=True)
        await owner.stop(timeout=None)

    async def _close(self, leaving: asyncio.Task[None]) -> None:
        """Wait for a dropped connection to end under one bound, and leave one that runs past it to :meth:`close`."""
        try:
            await asyncio.wait_for(asyncio.shield(leaving), timeout=self._close_timeout)
        except (TimeoutError, Exception):
            _log.warning("mcp server %s: a connection did not close in time", self._name)

    def _begin_stop(self) -> tuple[asyncio.Task[None], asyncio.Task[None]]:
        """Start the end of every connection once; the task :meth:`stop` waits for, and the one :meth:`close` does."""
        if self._stop_task is None or self._left_task is None:
            self.signal_stop()
            owners = [entry.owner for entry in self._entries.values() if entry.owner is not None]
            openings = [entry.opening for entry in self._entries.values() if entry.opening is not None]
            self._entries.clear()
            self._stop_task = asyncio.create_task(self._stop_all(owners, openings))
            self._left_task = asyncio.create_task(self._leave_all(self._stop_task))
        return self._stop_task, self._left_task

    async def _stop_all(self, owners: list[_O], openings: list[asyncio.Task[str]]) -> None:
        """Join every owner however long it takes; each caller of :meth:`stop` waits under its own bound."""
        closing = [task for tasks in self._closing.values() for task in tasks]
        await asyncio.gather(
            *(owner.stop(timeout=None) for owner in owners), *openings, *closing, return_exceptions=True
        )

    async def _leave_all(self, stopping: asyncio.Task[None]) -> None:
        """Join what *stopping* joins, and each connection dropped before it however long it takes."""
        await asyncio.gather(stopping, *self._leaving, return_exceptions=True)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now() -> float:
    """Read the clock the deadlines read."""
    instant = Deadline.after(0.0).at
    assert instant is not None
    return instant


async def _wait(tasks: list[asyncio.Task[None]], deadline: Deadline) -> bool:
    """Wait for each of *tasks* under *deadline*, leaving them running; ``False`` where the deadline passed first."""
    try:
        async with asyncio.timeout(deadline.remaining()):
            await asyncio.shield(asyncio.gather(*tasks, return_exceptions=True))
    except TimeoutError:
        return False
    return True


__all__ = [
    "CALLER_REFUSED_DETAIL",
    "INBOUND_TOKEN_DETAIL",
    "LOST_DETAIL",
    "MCP_CALLER_CONNECTIONS",
    "MCP_CALLER_IDLE_MS",
    "MCP_LIVE_CREDENTIALS",
    "MCP_POOL_SNAPSHOTS",
    "NAMELESS_DETAIL",
    "NO_CREDENTIAL_DETAIL",
    "OPEN_TIMEOUT_DETAIL",
    "STORE_FAILED_DETAIL",
    "STORE_TIMEOUT_DETAIL",
    "TOO_LARGE_DETAIL",
    "UNREACHABLE_DETAIL",
    "Answered",
    "CallerKey",
    "CallerPool",
    "PoolRefusal",
    "PooledOwner",
    "SnapshotShelf",
    "caller_key",
    "forwards_inbound_token",
    "is_inbound_token",
]
