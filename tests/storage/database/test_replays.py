"""The kept answers of keyed calls: the digests, the codec, the claim, the bounded wait and the reclaim.

The contract every storage that declares ``replay: keyed`` keeps is in
``tests.support.replay_contract``. This file pins what is the database
backend's own: the request id and the fingerprint as digests, the codec's
rules and refusals, the claim that lets one of two sends of a key run, the
wait a second send takes on each engine, a damaged answer, and the retention
pass that gives expired answers' space back. Each concurrency case holds one
send at a seam and counts the seams the other passes, never a clock.
"""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import json
import math
import os
import subprocess
import sys
import zlib
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime, timedelta
from enum import Enum, IntEnum
from types import MappingProxyType, SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from pydantic import BaseModel
from sqlalchemy import delete, event, insert, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError
from ulid import ULID

from tests.support.database_helpers import _url, begin_as_writer
from tests.support.lock_waits import lock_waiters, until_a_call_waits_on_a_lock
from tests.support.replay_contract import (
    ALICE,
    BOB,
    SYSTEM,
    Level,
    Name,
    answer_rows,
    counted,
    heads,
    replayed_apart,
    same_answer,
)
from tests.support.server_schemas import DRIVER_LEGS, server_storage, sibling
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.models import (
    Change,
    Edge,
    EdgeChange,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Row,
    SearchHit,
    SearchRegion,
)
from vfs.models.rows import build_vfs_tables
from vfs.ops import KEYED_OPS
from vfs.paths import TRASH_ROOT, Path
from vfs.results import (
    ANSWERS,
    EmbeddingReport,
    ErrorKind,
    Grant,
    Grants,
    Maintenance,
    Outcome,
    Ranking,
    RelabelReport,
    RenderingReport,
    ResultError,
    RetentionReport,
    Rows,
    Severity,
    classified,
)
from vfs.storage import MkdirCall, ResolvedPair
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import replays as replays_module
from vfs.storage.backends.database.core import BUSY_TIMEOUT_CAP
from vfs.storage.backends.database.dialects import POSTGRESQL, StaleSnapshot
from vfs.storage.backends.database.replays import (
    KeyedCall,
    ReplayStore,
    UnkeptAnswerError,
    answer_rules,
    checked_replay_hours,
    decode_answer,
    encode_answer,
    fingerprint_of,
)
from vfs.storage.backends.database.writes import measured_entries
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import request_id_of

if TYPE_CHECKING:
    import pathlib
    from collections.abc import AsyncGenerator, Awaitable, Callable

KEY = "job-7/step-1"
# What a keyed verb answers with: changes, edge changes, or the grants of a grant or a revoke.
KeyedAnswer = Rows[Change] | Rows[EdgeChange] | Grants
# The row each keyed verb answers with, and the grant a grant or a revoke answers with in its place.
KEYED_ROWS: dict[str, type[BaseModel]] = {
    **dict.fromkeys(("write", "edit", "mkdir", "delete", "restore", "copy", "move"), Change),
    **dict.fromkeys(("mkedge", "rmedge"), EdgeChange),
    **dict.fromkeys(("grant", "revoke"), Grant),
}
TRASH = Path(TRASH_ROOT)
LEGS = [pytest.param(None, id="sqlite"), *DRIVER_LEGS]
DEADLINE = 30


@asynccontextmanager
async def _storage(env_var: str | None, tmp_path: pathlib.Path, **options: Any) -> AsyncGenerator[DatabaseStorage]:
    """A storage on a SQLite file under *tmp_path*, or on the server *env_var* names, first touched."""
    if env_var is None:
        storage = DatabaseStorage(url=_url(tmp_path), **options)
        try:
            assert (await storage.first_touch()).success
            yield storage
        finally:
            await storage.close()
        return
    async with server_storage(env_var, **options) as storage:
        assert (await storage.first_touch()).success
        yield storage


class Seam:
    """A handler on one seam: it counts every call, and holds the calls numbered in *hold* until released."""

    def __init__(self, name: str, *, hold: tuple[int, ...] = (), raising: dict[int, BaseException] | None = None):
        self.name = name
        self.calls = 0
        self.hold = hold
        self.raising = raising or {}
        self.reached = asyncio.Event()
        self.release = asyncio.Event()

    async def __call__(self) -> None:
        self.calls += 1
        if self.calls in self.raising:
            raise self.raising[self.calls]
        if self.calls in self.hold:
            self.reached.set()
            await self.release.wait()


def _installed(stack: AsyncExitStack, *handlers: Seam) -> None:
    for handler in handlers:
        stack.enter_context(seams.installed(handler.name, handler))


def _started(stack: AsyncExitStack, call: Awaitable[Rows[Change]], *holds: Seam) -> asyncio.Future[Rows[Change]]:
    """*call* as a task that, however the test ends, has *holds* released and is ended under the deadline."""
    task = asyncio.ensure_future(call)
    stack.push_async_callback(_ended, task, holds)
    return task


async def _ended(task: asyncio.Future[Rows[Change]], holds: tuple[Seam, ...]) -> None:
    """Release *holds*, then wait for *task* under the deadline and cancel it past that, so teardown never waits."""
    for held in holds:
        held.release.set()
    await asyncio.wait({task}, timeout=DEADLINE)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def _until(condition: Callable[[], bool]) -> None:
    """Return once *condition* holds, under the test's deadline."""
    async with asyncio.timeout(DEADLINE):
        while not condition():
            await asyncio.sleep(0.005)


def _file(path: str, body: str) -> Entry:
    return Entry(path=Path(path), content=body)


def _append(storage: DatabaseStorage, key: str = KEY) -> Awaitable[Rows[Change]]:
    return storage.write(entries=[_file("/f.txt", "tail\n")], append=True, request_key=key, authority=ALICE)


# ---------------------------------------------------------------------------
# The request id and the fingerprint
# ---------------------------------------------------------------------------

_REQUEST_IDS = {
    "system": (SYSTEM, "k"),
    "alice": (ALICE, "k"),
    "alice-read": (Authority.of(Principal("alice", scopes=frozenset({"read"}))), "k"),
    "alice-and-bob": (
        Authority.on_behalf_of({Principal("alice"), Principal("bob")}, actor=Principal("alice")),
        "k",
    ),
}

PINNED_REQUEST_IDS = {
    "system": "1902fe8a874cc805396a4796a010432f350e430979eb39649b1a60265c9ff8cd",
    "alice": "90d7c97003f444dcc0078dddc19e3f98bdc40d6d6736b8b375e968f84fd32df1",
    "alice-read": "f8e726af4d7e80e936ea7ba370c41b16f354a6f45fc57c8298d0d6ec929be06c",
    "alice-and-bob": "34bbe829ae7b31c6751bd49c1259c5ffd8018783866f3445807bf4064b4176d0",
}

_DIGESTS_IN_A_FRESH_PROCESS = """
import json
from vfs.authority import Authority, Principal
from vfs.storage.backends.database.replays import fingerprint_of
from vfs.storage.request_keys import request_id_of
from vfs.paths import Path
alice = Authority.of(Principal("alice"))
pair = Authority.on_behalf_of({Principal("bob"), Principal("alice")}, actor=Principal("alice"))
print(json.dumps([
    request_id_of(alice, "k"),
    request_id_of(pair, "k"),
    fingerprint_of("mkdir", {"path": Path("/d"), "parents": True, "exist_ok": False}),
]))
"""


def _fresh_process_digests() -> list[str]:
    """The three digests :data:`_DIGESTS_IN_A_FRESH_PROCESS` prints, under a hash seed of its own."""
    env = {**os.environ, "PYTHONHASHSEED": "4242"}
    run = subprocess.run(
        [sys.executable, "-c", _DIGESTS_IN_A_FRESH_PROCESS], capture_output=True, text=True, env=env, timeout=120
    )
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_a_request_id_is_the_digest_of_its_owner_and_key() -> None:
    """Breaks if the owner's form leaves a field out, hashes in set order, or keys on how the proof arrived."""
    found = {label: request_id_of(who, key) for label, (who, key) in _REQUEST_IDS.items()}
    assert found == PINNED_REQUEST_IDS
    assert all(len(digest) == 64 and digest == digest.lower() for digest in found.values())
    reversed_pair = Authority.on_behalf_of({Principal("bob"), Principal("alice")}, actor=Principal("alice"))
    assert request_id_of(reversed_pair, "k") == found["alice-and-bob"]
    changed = {
        request_id_of(Authority.of(Principal("bob")), "k"),
        request_id_of(Authority.on_behalf_of({Principal("alice")}, actor=Principal("bob")), "k"),
        request_id_of(Authority.of(Principal("alice", kind="service")), "k"),
        request_id_of(ALICE, "k2"),
    }
    assert len(changed) == 4 and not changed & set(found.values())
    assert request_id_of(Authority.of(Principal("alice"), source_identity="other"), "k") == found["alice"]
    assert request_id_of(Authority.of(Principal(Name("alice"))), "k") == found["alice"]
    alice, pair, _mkdir = _fresh_process_digests()
    assert (alice, pair) == (found["alice"], found["alice-and-bob"])


def test_a_request_id_through_a_session_differs_from_the_same_call_through_none_and_through_another_session() -> None:
    """Guards a kept answer handed to another session of the same people: the folder enters the digest."""
    through_none = request_id_of(ALICE, "k")
    first = request_id_of(ALICE.in_session("/tmp/alice/s1"), "k")
    second = request_id_of(ALICE.in_session("/tmp/alice/s2"), "k")
    assert len({through_none, first, second}) == 3
    assert through_none == PINNED_REQUEST_IDS["alice"]
    assert first == request_id_of(ALICE.in_session("/tmp/alice/s1"), "k")


async def _measured(*entries: Entry) -> list[Entry]:
    measured, refused = await measured_entries(list(entries), None)  # ty: ignore[invalid-argument-type]
    assert not refused
    return measured


def _write(entries: list[Entry], **changes: Any) -> dict[str, Any]:
    return {"entries": entries, "if_vids": None, "if_absent": False, "append": False, "parents": False, **changes}


PINNED_FINGERPRINTS: dict[str, str] = {
    "write": "26b053b5736efbdbe78709335694d13c5a446f6bb3458086effe37fa4a02a8a5",
    "edit": "8755c7465d5945299fe978f8ad5315ab6a4e4c6fce69b18b67c0675e4f351ef3",
    "delete": "622768169d542a1f859fa57d05363ebc05acdf095e9d8954b095361b336bf2ff",
    "restore": "775f29e390f9244cded92f542ac43a8ead375d24a917e91cb033392ce391714a",
    "mkdir": "f0222c058a31bfaa6416ee896a85b4e16e978e5e78d591f385cdd571199f8f91",
    "copy": "8322bb0a8ca831e37b6afc50d87a4099c2f6e224220b0875575a5c52efba01f9",
    "move": "b2c714f82cd7278f920cc8435c73f4a00196c5595cd9d0fcebc87388e47595a1",
    "mkedge": "8f43237c9b2f2a8c01bd52276d56b6b3e7727a88aad706340a79a316c3f9ba55",
    "rmedge": "3f02a4601e47eb9112143f2b881a45731e22c7e49017701075f4ffeeadf91c66",
    "grant": "5ca0c3de0522f06875fa8f167375f99147bf8f659e3eb143d5a5920f26e94d55",
    "revoke": "6cba370193add14e6eaaf6c3c319ce5f574cdfd7289ab4c74a6d4abe96a69a64",
}


async def test_a_fingerprint_is_the_digest_of_the_effective_call() -> None:
    """Breaks if an argument the body reads is left out, or a stamp the router adds anew is put in."""
    [one] = await _measured(_file("/a.txt", "alpha\n"))
    [other_body] = await _measured(_file("/a.txt", "omega\n"))
    [other_mime] = await _measured(Entry(path=Path("/a.txt"), content="alpha\n", mime_type="text/x-other"))
    # A model's validator refuses both bodies, and a copy does not run it: the storage is handed both that way.
    [both] = await _measured(Entry(path=Path("/a.txt"), data=b"alpha\n").model_copy(update={"content": "alpha\n"}))
    [second] = await _measured(_file("/b.txt", "beta\n"))
    edge = Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type="cites", weight=0.5)
    pair = ResolvedPair(Path("/a.txt"), Path("/c.txt"))
    calls: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {
        "write": (
            _write([one]),
            [
                _write([other_body]),
                _write([other_mime]),
                _write([both]),
                # A write that sets or clears the executable bit is another call than one that keeps it.
                _write([one.model_copy(update={"executable": True})]),
                _write([one.model_copy(update={"executable": False})]),
                _write([one, second]),
                _write([one], if_vids={Path("/a.txt"): "absent"}),
                _write([one], if_absent=True),
                _write([one], append=True),
                _write([one], parents=True),
            ],
        ),
        "edit": (
            {"targets": [Path("/a.txt")], "edits": [EditOperation("a", "b")], "if_vids": None},
            [
                {"targets": [Path("/b.txt")], "edits": [EditOperation("a", "b")], "if_vids": None},
                {"targets": [Path("/a.txt")], "edits": [EditOperation("a", "c")], "if_vids": None},
                {"targets": [Path("/a.txt")], "edits": [EditOperation("x", "b")], "if_vids": None},
                {"targets": [Path("/a.txt")], "edits": [EditOperation("a", "b", True)], "if_vids": None},
                {
                    "targets": [Path("/a.txt")],
                    "edits": [EditOperation("a", "b")],
                    "if_vids": {Path("/a.txt"): "absent"},
                },
            ],
        ),
        "delete": (
            {"targets": [Path("/a.txt")], "cascade": True, "if_vids": None},
            [
                {"targets": [Path("/b.txt")], "cascade": True, "if_vids": None},
                {"targets": [Path("/a.txt")], "cascade": False, "if_vids": None},
                {"targets": [Path("/a.txt")], "cascade": True, "if_vids": {Path("/a.txt"): "absent"}},
            ],
        ),
        "restore": (
            {"targets": [Path("/a.txt")], "if_vids": None},
            [
                {"targets": [Path("/b.txt")], "if_vids": None},
                {"targets": [Path("/a.txt")], "if_vids": {Path("/a.txt"): "absent"}},
            ],
        ),
        "mkdir": (
            {"path": Path("/d"), "parents": True, "exist_ok": False},
            [
                {"path": Path("/e"), "parents": True, "exist_ok": False},
                {"path": Path("/d"), "parents": False, "exist_ok": False},
                {"path": Path("/d"), "parents": True, "exist_ok": True},
            ],
        ),
        "copy": (
            {"operations": [pair], "replace": False, "if_vids": None, "if_dest_vids": None},
            [
                {
                    "operations": [ResolvedPair(Path("/a.txt"), Path("/e.txt"))],
                    "replace": False,
                    "if_vids": None,
                    "if_dest_vids": None,
                },
                {"operations": [pair], "replace": True, "if_vids": None, "if_dest_vids": None},
                {"operations": [pair], "replace": False, "if_vids": {Path("/a.txt"): "absent"}, "if_dest_vids": None},
                {"operations": [pair], "replace": True, "if_vids": None, "if_dest_vids": {Path("/c.txt"): "absent"}},
            ],
        ),
        "move": (
            {"operations": [pair], "replace": False, "if_vids": None, "if_dest_vids": None},
            [
                {
                    "operations": [ResolvedPair(Path("/b.txt"), Path("/c.txt"))],
                    "replace": False,
                    "if_vids": None,
                    "if_dest_vids": None,
                },
                {"operations": [pair], "replace": True, "if_vids": None, "if_dest_vids": None},
                {"operations": [pair], "replace": False, "if_vids": {Path("/a.txt"): "absent"}, "if_dest_vids": None},
                {"operations": [pair], "replace": True, "if_vids": None, "if_dest_vids": {Path("/c.txt"): "absent"}},
            ],
        ),
        "mkedge": (
            {"edges": [edge], "provenance": "system"},
            [
                {"edges": [edge.model_copy(update={"source": Path("/x.txt")})], "provenance": "system"},
                {"edges": [edge.model_copy(update={"target": Path("/x.txt")})], "provenance": "system"},
                {"edges": [edge.model_copy(update={"edge_type": "refs"})], "provenance": "system"},
                {"edges": [edge.model_copy(update={"weight": 0.25})], "provenance": "system"},
                {"edges": [edge.model_copy(update={"distance": 2.0})], "provenance": "system"},
                {"edges": [edge], "provenance": "agent"},
            ],
        ),
        "rmedge": ({"edges": [edge]}, [{"edges": [edge.model_copy(update={"edge_type": "refs"})]}]),
        "grant": (
            {"path": Path("/d"), "principal": "bob", "level": "read"},
            [
                {"path": Path("/e"), "principal": "bob", "level": "read"},
                {"path": Path("/d"), "principal": "carol", "level": "read"},
                {"path": Path("/d"), "principal": "bob", "level": "read_write"},
            ],
        ),
        "revoke": (
            {"path": Path("/d"), "principal": "bob"},
            [{"path": Path("/e"), "principal": "bob"}, {"path": Path("/d"), "principal": "carol"}],
        ),
    }
    found = {}
    for op, (base, variants) in calls.items():
        found[op] = fingerprint_of(op, base)
        digests = {fingerprint_of(op, variant) for variant in variants}
        assert len(digests) == len(variants) and found[op] not in digests, op
    assert found == PINNED_FINGERPRINTS
    assert fingerprint_of("mkdir", {"path": Path("/d"), "parents": True, "exist_ok": False}) != found["write"]
    stamped = one.model_copy(
        update={
            "created_at": datetime(2001, 1, 1, tzinfo=UTC),
            "updated_at": datetime(2002, 1, 1, tzinfo=UTC),
            "deleted_at": datetime(2003, 1, 1, tzinfo=UTC),
            "lines": 99,
            "size_bytes": 99,
        }
    )
    assert fingerprint_of("write", _write([stamped])) == found["write"]
    two = {Path("/a.txt"): "absent", Path("/b.txt"): "absent"}
    assert fingerprint_of("write", _write([one], if_vids=two)) == fingerprint_of(
        "write", _write([one], if_vids=dict(reversed(two.items())))
    )
    assert fingerprint_of("write", _write([one], if_vids=MappingProxyType(two))) == fingerprint_of(
        "write", _write([one], if_vids=two)
    )
    assert fingerprint_of("write", _write([one], if_vids={})) == found["write"]
    assert fingerprint_of("write", _write([second, one])) != fingerprint_of("write", _write([one, second]))
    zero, minus_zero = (edge.model_copy(update={"weight": w}) for w in (0.0, -0.0))
    assert fingerprint_of("rmedge", {"edges": [zero]}) != fingerprint_of("rmedge", {"edges": [minus_zero]})
    assert fingerprint_of("write", _write([both])) != fingerprint_of("write", _write([one]))
    *_, mkdir = _fresh_process_digests()
    assert mkdir == found["mkdir"]


@pytest.mark.parametrize("op", ["move", "copy"])
async def test_replace_flag_changes_replay_fingerprint_and_refuses_mismatch(op: str) -> None:
    storage = InMemoryStorage()
    assert (await storage.write(entries=[_file("/a.txt", "a")])).success is True
    method = getattr(storage, op)
    pair = [ResolvedPair(Path("/a.txt"), Path("/b.txt"))]
    first = await method(operations=pair, replace=False, request_key=KEY, authority=ALICE)
    assert first.success is True
    mismatch = await method(operations=pair, replace=True, request_key=KEY, authority=ALICE)
    assert mismatch.success is False
    assert [e.kind for e in mismatch.errors] == [ErrorKind.invalid]
    await storage.close()


# The methods whose path and paths are one argument to the fingerprint, and what no fingerprint names.
_TARGETED = {"edit", "delete", "restore"}
# ``filing`` says whose record the change joins and ``held`` what its caller may name, not what the call asks for.
_NOT_FINGERPRINTED = {"self", "authority", "request_key", "filing", "held"}

_KEYED_CALLS: dict[str, Callable[[DatabaseStorage], Awaitable[KeyedAnswer]]] = {
    "write": lambda s: s.write(entries=[_file("/n.txt", "n")], request_key="w", authority=ALICE),
    "edit": lambda s: s.edit(path=Path("/a.txt"), edits=[EditOperation("a", "b")], request_key="e", authority=ALICE),
    "mkdir": lambda s: s.mkdir(path=Path("/m"), request_key="m", authority=ALICE),
    "delete": lambda s: s.delete(path=Path("/b.txt"), request_key="d", authority=ALICE),
    "restore": lambda s: s.restore(path=Path("/b.txt"), request_key="r", authority=ALICE),
    "copy": lambda s: s.copy(
        operations=[ResolvedPair(Path("/a.txt"), Path("/c.txt"))], request_key="c", authority=ALICE
    ),
    "move": lambda s: s.move(
        operations=[ResolvedPair(Path("/c.txt"), Path("/v.txt"))], request_key="v", authority=ALICE
    ),
    "mkedge": lambda s: s.mkedge(
        edges=[Edge(source=Path("/a.txt"), target=Path("/v.txt"), edge_type="x")], request_key="k", authority=ALICE
    ),
    "rmedge": lambda s: s.rmedge(
        edges=[Edge(source=Path("/a.txt"), target=Path("/v.txt"), edge_type="x")], request_key="u", authority=ALICE
    ),
    "grant": lambda s: s.grant(path=Path("/m"), principal="bob", level="read", request_key="g", authority=ALICE),
    "revoke": lambda s: s.revoke(path=Path("/m"), principal="bob", request_key="o", authority=ALICE),
}


async def test_every_keyed_method_fingerprints_every_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    """Breaks for a keyed method that gains an argument its fingerprint does not name."""
    storage = InMemoryStorage()
    seen: dict[str, set[str]] = {}
    prepare = replays_module.ReplayStore.prepare

    async def spied(
        self: Any, op: str, request_key: str, authority: Any, arguments: dict[str, Any], answer: Any
    ) -> Any:
        seen[op] = set(arguments)
        return await prepare(self, op, request_key, authority, arguments, answer)

    monkeypatch.setattr(replays_module.ReplayStore, "prepare", spied)
    try:
        assert (await storage.write(entries=[_file("/a.txt", "a"), _file("/b.txt", "b")])).success
        for op, call in _KEYED_CALLS.items():
            result = await call(storage)
            assert result.success, (op, result.errors)
    finally:
        await storage.close()
    for op in _KEYED_CALLS:
        parameters = set(inspect.signature(getattr(DatabaseStorage, op)).parameters) - _NOT_FINGERPRINTED
        if op in _TARGETED:
            parameters = (parameters - {"path", "paths"}) | {"targets"}
        assert seen[op] == parameters, op


async def test_a_keyed_edge_call_replays_whatever_ends_its_caller_holds_now() -> None:
    """Breaks if the ends a caller was proven to hold, a fact of its rights, joined a keyed call's fingerprint."""
    storage = InMemoryStorage()
    seam = Path("/.vfs/bin/wc")
    edge = Edge(source=Path("/a.txt"), target=seam, edge_type="x")
    try:
        anchored = await storage.write(entries=[_file("/a.txt", "a"), _file(seam, "")], parents=True)
        assert anchored.success, anchored.errors
        assert (await storage.set_posture(path=Path("/.vfs"), posture="none")).success
        unheld = await storage.mkedge(edges=[edge], request_key="n", authority=ALICE)
        assert [error.kind for error in unheld.errors] == [ErrorKind.not_found]
        assert (await storage.grant(path=seam, principal="alice", level="read")).success
        first = await storage.mkedge(edges=[edge], request_key="k", authority=ALICE)
        assert first.success, first.errors
        assert (await storage.revoke(path=seam, principal="alice")).success
        again = await storage.mkedge(edges=[edge], request_key="k", authority=ALICE)
        assert again.success, again.errors
        assert [(row.path, row.status) for row in again.rows] == [(row.path, row.status) for row in first.rows]
    finally:
        await storage.close()


def test_a_fingerprint_spells_an_int_apart_and_refuses_an_argument_it_cannot_spell() -> None:
    """Breaks if an int and its float share a digest, or an argument with no canonical form is hashed anyway."""
    assert fingerprint_of("write", {"n": Kind.ONE}) == fingerprint_of("write", {"n": 1})
    assert fingerprint_of("write", {"n": 1}) != fingerprint_of("write", {"n": 1.0})
    with pytest.raises(TypeError, match="a keyed call's argument has no canonical form: object"):
        fingerprint_of("write", {"n": object()})


# ---------------------------------------------------------------------------
# The codec
# ---------------------------------------------------------------------------


class Kind(IntEnum):
    ONE = 1


class Plain(Enum):
    ONE = "one"


class Wide(float):
    __slots__ = ()


async def _lawful_answers() -> list[tuple[str, KeyedAnswer]]:
    """The successful answers of the eleven verbs to keyless calls, their corner cases among them.

    Written from a read of every success path of the eleven verbs and every warning or info record they
    build: ``rmedge``'s missing edge and ``revoke``'s missing grant are the only two, and no answer holds
    an extra: ``grant`` and ``revoke`` fill the ``grants`` of their own answer.
    """
    storage = InMemoryStorage()
    system = Authority.system()

    def edge(weight: float | None = None, distance: float | None = None, kind: str = "cites") -> Edge:
        return Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type=kind, weight=weight, distance=distance)

    calls: list[tuple[str, Callable[[], Awaitable[KeyedAnswer]]]] = [
        ("write one", lambda: storage.write(entries=[_file("/a.txt", "one\n")], authority=system)),
        (
            "write two",
            lambda: storage.write(
                entries=[_file("/b.txt", "b\n"), Entry(path=Path("/c.md"), content="# c\n", mime_type="text/markdown")]
            ),
        ),
        ("write bytes", lambda: storage.write(entries=[Entry(path=Path("/bin.dat"), data=b"\x00\xff\x10")])),
        ("write overwrite", lambda: storage.write(entries=[_file("/a.txt", "one\ntwo\n")])),
        ("write unchanged", lambda: storage.write(entries=[_file("/a.txt", "one\ntwo\n")])),
        ("write append", lambda: storage.write(entries=[_file("/a.txt", "three\n")], append=True)),
        ("write if_absent", lambda: storage.write(entries=[_file("/new.txt", "n\n")], if_absent=True)),
        ("write parents", lambda: storage.write(entries=[_file("/d/e/f.txt", "f\n")], parents=True)),
        ("edit", lambda: storage.edit(path=Path("/a.txt"), edits=[EditOperation("three", "four")])),
        ("edit replace_all", lambda: storage.edit(path=Path("/a.txt"), edits=[EditOperation("o", "0", True)])),
        ("mkdir", lambda: storage.mkdir(path=Path("/m"))),
        ("mkdir parents", lambda: storage.mkdir(path=Path("/p/q/r"), parents=True)),
        ("mkdir exist_ok", lambda: storage.mkdir(path=Path("/m"), exist_ok=True)),
        ("copy file", lambda: storage.copy(operations=[ResolvedPair(Path("/new.txt"), Path("/m/g.txt"))])),
        ("copy directory", lambda: storage.copy(operations=[ResolvedPair(Path("/d"), Path("/d2"))])),
        ("move file", lambda: storage.move(operations=[ResolvedPair(Path("/m/g.txt"), Path("/m/h.txt"))])),
        ("move directory", lambda: storage.move(operations=[ResolvedPair(Path("/d2"), Path("/d3"))])),
        ("mkedge plain", lambda: storage.mkedge(edges=[edge(kind="plain")])),
        ("mkedge finite", lambda: storage.mkedge(edges=[edge(0.5, 2.0)])),
        (
            "mkedge extremes",
            lambda: storage.mkedge(edges=[edge(-0.0, 1.7976931348623157e308, "ext"), edge(5e-324, -1e-300, "tiny")]),
        ),
        ("mkedge agent", lambda: storage.mkedge(edges=[edge(1.0, None, "byagent")], provenance="agent")),
        ("rmedge finite", lambda: storage.rmedge(edges=[edge(0.5, 2.0)])),
        ("rmedge missing", lambda: storage.rmedge(edges=[edge(0.5, 2.0)])),
        ("delete file", lambda: storage.delete(path=Path("/new.txt"))),
        ("delete cascade", lambda: storage.delete(path=Path("/d3"))),
        ("restore file", lambda: storage.restore(path=Path("/new.txt"))),
        ("grant", lambda: storage.grant(path=Path("/m"), principal="alice", level="read")),
        ("grant replaces", lambda: storage.grant(path=Path("/m"), principal="alice", level="read_write")),
        ("grant enum level", lambda: storage.grant(path=Path("/m"), principal="erin", level=Level.READ)),  # ty: ignore[invalid-argument-type]
        (
            "grant by a subclass sub",
            lambda: storage.grant(
                path=Path("/m"), principal="erin", level="read", authority=Authority.of(Principal(Name("carol")))
            ),
        ),
        ("revoke subclass", lambda: storage.revoke(path=Path("/m"), principal=Name("erin"))),
        ("revoke", lambda: storage.revoke(path=Path("/m"), principal="alice")),
        ("revoke missing", lambda: storage.revoke(path=Path("/m"), principal="alice")),
        ("revoke missing subclass", lambda: storage.revoke(path=Path("/m"), principal=Name("alice"))),
    ]
    answers: list[tuple[str, KeyedAnswer]] = []
    try:
        for label, call in calls:
            result = await call()
            assert result.success, (label, result.errors)
            answers.append((label, result))
        batch = [_file(f"/batch/d{i % 100:03}/f{i:05}.txt", f"body {i}\n") for i in range(10_000)]
        answers.append(("write 10,000", await storage.write(entries=batch, parents=True)))
    finally:
        await storage.close()
    return answers


def _built_answers() -> list[tuple[str, Ranking | Rows[GrepHit]]]:
    """Answers built for the test: every non-finite float, datetimes in free-form places, and subclasses kept plain.

    Each but the last two is an answer of ``search``, the verb whose row holds a score and its regions;
    the last two are a ranking with how it was made, and an answer of ``grep`` with its lines and a count.
    """
    when = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
    nan_row = SearchHit(path=Path("/a"), score=math.nan, regions=(SearchRegion(start=1, end=2, score=math.nan),))
    warning = classified(ErrorKind.not_found, severity=Severity.warning, data={"x": math.inf, "y": -0.0})
    subclasses = {"level": Level.READ, "path": Path("/p"), "name": Name("n"), "kind": Kind.ONE}
    region = SearchRegion(
        start=3, end=4, score=0.5, content="needle", preview="**needle**", preview_start=3, preview_end=4
    )
    line = GrepLine(number=2, start=1, end=3, content="one\nneedle\nthree")
    return [
        ("nan score", Ranking(ops=("search",), rows=[nan_row])),
        ("free-form floats", Ranking(ops=("search",), floats=[math.inf, -math.inf, math.nan, -0.0])),
        ("error data float", Ranking(ops=("search",), errors=[warning])),
        ("datetime in a list", Ranking(ops=("search",), times=[{"at": [when, "x"]}])),
        (
            "datetime in an extra and in error data",
            Ranking(
                ops=("search",),
                stamp=when,
                errors=[classified(ErrorKind.not_found, severity=Severity.warning, data={"at": [when]})],
            ),
        ),
        (
            "subclasses",
            Ranking(
                ops=("search",),
                kept=subclasses,
                errors=[classified(ErrorKind.not_found, severity=Severity.warning, data=subclasses)],
            ),
        ),
        (
            "legs and statistics",
            Ranking(
                ops=("search",),
                rows=[SearchHit(path=Path("/b"), score=1.5, regions=(region,))],
                legs={"lexical": {"hits": 1, "bound": math.inf}, "at": when},
                lexical_stats={"n_docs": 2, "avg_dl": 3.5, "terms": {"needle": {"df": 1, "idf": -0.0}}},
            ),
        ),
        (
            "grep lines and a count",
            Rows[GrepHit](
                ops=("grep",),
                rows=[GrepHit(path=Path("/c"), lines=(line,)), GrepHit(path=Path("/d"), count=2)],
            ),
        ),
    ]


async def test_the_codec_keeps_every_answer_equal() -> None:
    """Breaks if the codec drops a non-finite float, a datetime, a mask or the sign of a zero, or keeps a subclass."""
    for label, answer in [*await _lawful_answers(), *_built_answers()]:
        packed = encode_answer(answer)
        back = decode_answer(answer.ops[0], [(0, packed)])
        assert isinstance(back, Rows | Grants), label
        assert same_answer(answer, back), label
        if isinstance(answer, Grants) or isinstance(back, Grants):
            # A grant is no row: its answer holds its grants in a field of its own, and nothing as an extra.
            assert type(back) is Grants and not back.model_extra, label
            continue
        # An edge change holds no mask; every row of an entry does.
        masks = [row.populated for row in back.rows if isinstance(row, EntryRow)]
        assert masks == [row.populated for row in answer.rows if isinstance(row, EntryRow)], label
    _label, built = _built_answers()[1]
    back = decode_answer("search", [(0, encode_answer(built))])
    assert back is not None
    floats = (back.model_extra or {})["floats"]
    assert floats[:2] == [math.inf, -math.inf] and math.isnan(floats[2])
    assert math.copysign(1.0, floats[3]) == -1.0
    _label, stamped = _built_answers()[4]
    back = decode_answer("search", [(0, encode_answer(stamped))])
    assert back is not None
    assert type((back.model_extra or {})["stamp"]) is datetime
    assert [type(value) for value in (back.errors[0].data or {})["at"]] == [datetime]
    _label, kept = _built_answers()[5]
    back = decode_answer("search", [(0, encode_answer(kept))])
    assert back is not None
    plain = (back.model_extra or {})["kept"]
    assert [type(plain[key]) for key in ("level", "path", "name", "kind")] == [str, str, str, int]
    assert [type(value) for value in (back.errors[0].data or {}).values()] == [str, str, str, int]


def test_the_codec_keeps_a_report_an_answer_holds_as_one_model() -> None:
    """Breaks if a field that holds one model, a posture's relabel or a pass's report, is lost or kept as an extra."""
    everyone = Grant(principal_id="*", path_prefix="/", level="read")
    relabel = RelabelReport(rows=3, statements=2, transactions=1)
    rendering, embedding = RenderingReport(rendered=2, cached=1), EmbeddingReport(model="m@8", embedded=3)
    retention = RetentionReport(destroyed=2, orphans_reclaimed=1, ran_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    answers: list[Outcome] = [
        Grants(ops=("set_posture",), grants=(everyone,), relabel=relabel),
        Maintenance(ops=("rebuild",), rendering=rendering, embedding=embedding, retention=retention),
    ]
    for answer in answers:
        back = decode_answer(answer.ops[0], [(0, encode_answer(answer))])
        assert back is not None
        assert type(back) is type(answer) and back == answer and not back.model_extra, answer.ops


class Special(Change):
    """A row of a model the codec has no plan for."""


async def test_a_keyed_write_that_sets_the_executable_bit_is_kept_with_its_bit(tmp_path: pathlib.Path) -> None:
    """Breaks if a resend applies the write again, or a resend with another bit passes for the same call."""
    async with _storage(None, tmp_path) as storage:
        script = Entry(path=Path("/s.sh"), content="echo hi\n", executable=True)
        first = await storage.write(entries=[script], request_key=KEY, authority=ALICE)
        again = await storage.write(entries=[script], request_key=KEY, authority=ALICE)
        assert first.success is True and [e.kind for e in again.errors] == [ErrorKind.replayed]
        assert again.rows == first.rows
        cleared = script.model_copy(update={"executable": False})
        other = await storage.write(entries=[cleared], request_key=KEY, authority=ALICE)
        assert other.success is False and ErrorKind.replayed not in [e.kind for e in other.errors]
        [kept] = (await storage.stat(path=Path("/s.sh"), authority=ALICE)).rows
        assert (kept.executable, kept.version) == (True, 1)


def test_the_equality_of_answers_tells_apart_what_a_codec_could_lose() -> None:
    """Breaks if the tests' equality calls two answers equal across a model, a float's type, a key or a length."""
    unequal = [
        (Rows[Change](ops=("write",)), Change(path=Path("/a"))),
        (Grants(ops=("grants",), grants=()), Grants(ops=("grants",))),
        (1.0, 1),
        ({"a": 1}, {"b": 1}),
        ([1, 2], [1]),
        ((1,), [1]),
    ]
    assert [same_answer(first, second) for first, second in unequal] == [False] * len(unequal)
    assert same_answer({"n": [math.nan, -0.0]}, {"n": [math.nan, -0.0]})


_REFUSED: list[tuple[str, Outcome, str, list[Any]]] = [
    ("model subclass", Rows[Change](ops=("write",), rows=[Special(path=Path("/a"))]), "Special", ["rows", 0]),
    ("unparametrized rows", Rows(ops=("write",), rows=[Change(path=Path("/a"))]), "Rows", []),
    ("the bare envelope", Outcome(ops=("write",)), "Outcome", []),
    ("tuple in an extra", Rows[Change](ops=("write",), bad=("x",)), "tuple", ["bad"]),
    (
        "tuple in error data",
        Rows[Change](
            ops=("write",),
            errors=[ResultError(kind="vfs.not_found", message="m", severity="warning", data={"t": (1,)})],
        ),
        "tuple",
        ["errors", 0, "data", "t"],
    ),
    (
        "datetime in a tuple",
        Rows[Change](ops=("write",), bad=[(datetime(2026, 1, 1, tzinfo=UTC),)]),
        "tuple",
        ["bad", 0],
    ),
    ("frozenset", Rows[Change](ops=("write",), bad=frozenset({"x"})), "frozenset", ["bad"]),
    ("set", Rows[Change](ops=("write",), bad={"x"}), "set", ["bad"]),
    ("int key", Rows[Change](ops=("write",), bad={1: "x"}), "a dict key of type int", ["bad"]),
    (
        "None key",
        Rows[Change](
            ops=("write",),
            errors=[ResultError(kind="vfs.not_found", message="m", severity="warning", data={"n": {None: 1}})],
        ),
        "a dict key of type NoneType",
        ["errors", 0, "data", "n"],
    ),
    (
        "float subclass",
        Rows[Change](
            ops=("write",),
            errors=[ResultError(kind="vfs.not_found", message="m", severity="warning", data={"w": Wide(1.5)})],
        ),
        "Wide",
        ["errors", 0, "data", "w"],
    ),
    (
        "plain enum",
        Rows[Change](
            ops=("write",),
            errors=[ResultError(kind="vfs.not_found", message="m", severity="warning", data={"e": Plain.ONE})],
        ),
        "Plain",
        ["errors", 0, "data", "e"],
    ),
    ("object", Rows[Change](ops=("write",), bad=object()), "object", ["bad"]),
]


@pytest.mark.parametrize(("label", "answer", "shape", "place"), _REFUSED, ids=[case[0] for case in _REFUSED])
def test_the_codec_refuses_a_shape_no_verb_can_produce(
    label: str, answer: Outcome, shape: str, place: list[Any]
) -> None:
    """Breaks if a shape JSON gives back as another type or value, or a type no verb names, is kept."""
    with pytest.raises(UnkeptAnswerError) as refused:
        encode_answer(answer)
    assert (refused.value.shape, refused.value.place) == (shape, place), label
    assert str(refused.value) == f"{shape} at {json.dumps(place)}"


# The rule of every field of an entry's row, which a change and a hit carry too.
_ENTRY_ROW_RULES = {
    "path": "text",
    "kind": "text",
    "content": "text",
    "data": "bytes",
    "source": "text",
    "render_status": "text",
    "content_hash": "text",
    "mime_type": "text",
    "size_bytes": "integer",
    "executable": "boolean",
    "can_read": "boolean",
    "can_write": "boolean",
    "version": "integer",
    "vid": "text",
    "created_at": "datetime",
    "updated_at": "datetime",
    "deleted_at": "datetime",
    "range_start": "integer",
    "range_length": "integer",
    "range_verified": "boolean",
    "populated": "text list",
}
# The rule of every field of an edge's row, which an edge change carries too.
_EDGE_ROW_RULES = {
    "path": "text",
    "source": "text",
    "type": "text",
    "target": "text",
    "weight": "float",
    "distance": "float",
}
# The rule of every field of each row a plain answer of rows holds, by the row's name.
_ROW_RULES = {
    "EntryRow": _ENTRY_ROW_RULES,
    "Change": _ENTRY_ROW_RULES | {"status": "text"},
    "GrepHit": _ENTRY_ROW_RULES | {"lines": "GrepLine list", "count": "integer"},
    "EdgeChange": _EDGE_ROW_RULES | {"status": "text"},
}
# The rule of every field of the envelope, which every answer carries, and of an answer of rows but its rows.
_OUTCOME_RULES = {"ops": "text list", "errors": "ResultError list", "(extras)": "free-form"}
_ROWS_RULES = _OUTCOME_RULES | {"next_after": "text"}
# The rule of every field of a search's answer, which names its own fields, and of the hit it holds.
_RANKING_RULES = _ROWS_RULES | {"rows": "SearchHit list", "legs": "free-form", "lexical_stats": "free-form"}
_SEARCH_HIT_RULES = _ENTRY_ROW_RULES | {"score": "float", "regions": "SearchRegion list", "region_count": "integer"}
_VERSIONS_RULES = _ROWS_RULES | {"rows": "VersionRow list", "next_versions": "text map"}
_VERSION_ROW_RULES = _ENTRY_ROW_RULES | {
    "actor": "text",
    "provenance": "text",
    "source_identity": "text",
    "subjects": "text list",
    "grant_revision": "integer",
    "lines_added": "integer",
    "lines_removed": "integer",
    "accepted_as_version": "integer",
}
# The rule of every field of each answer that holds no rows, and of each model it holds, by the model's name.
_ROWLESS_RULES = {
    "Outcome": _OUTCOME_RULES,
    "Graph": _OUTCOME_RULES | {"nodes": "Node list", "edges": "EdgeRow list"},
    "Node": _ENTRY_ROW_RULES | {"depth": "integer"},
    "EdgeRow": _EDGE_ROW_RULES,
    "Grants": _OUTCOME_RULES | {"grants": "Grant list", "members": "Membership list", "relabel": "RelabelReport"},
    "Grant": {
        "principal_id": "text",
        "path_prefix": "text",
        "level": "text",
        "granted_by": "text",
        "granted_at": "datetime",
        "revision": "integer",
    },
    "Membership": {"principal_id": "text", "group_id": "text", "granted_by": "text", "granted_at": "datetime"},
    "RelabelReport": {"rows": "integer", "statements": "integer", "transactions": "integer"},
    "Maintenance": _OUTCOME_RULES
    | {"rendering": "RenderingReport", "embedding": "EmbeddingReport", "retention": "RetentionReport"},
    "RenderingReport": {
        "rendered": "integer",
        "empty": "integer",
        "unsupported": "integer",
        "failed": "integer",
        "cached": "integer",
        "unrendered": "integer",
    },
    "EmbeddingReport": {
        "model": "text",
        "embedded": "integer",
        "cached": "integer",
        "tokens": "integer",
        "requests": "integer",
        "truncated": "integer",
        "unembedded": "integer",
        "refused": "integer",
    },
    "RetentionReport": {
        "destroyed": "integer",
        "orphans_reclaimed": "integer",
        "history_removed": "integer",
        "ran_at": "datetime",
    },
}

# Every field an answer can carry, by model and name, with the rule the codec carries it by.
_RULES = {
    **{
        (f"Rows[{row}]", name): rule
        for row in _ROW_RULES
        for name, rule in (_ROWS_RULES | {"rows": f"{row} list"}).items()
    },
    **{(row, name): rule for row, fields in _ROW_RULES.items() for name, rule in fields.items()},
    **{("Ranking", name): rule for name, rule in _RANKING_RULES.items()},
    **{("SearchHit", name): rule for name, rule in _SEARCH_HIT_RULES.items()},
    **{("Versions", name): rule for name, rule in _VERSIONS_RULES.items()},
    **{("VersionRow", name): rule for name, rule in _VERSION_ROW_RULES.items()},
    **{(model, name): rule for model, fields in _ROWLESS_RULES.items() for name, rule in fields.items()},
    ("Run", "ops"): "text list",
    ("Run", "errors"): "ResultError list",
    ("Run", "stdout"): "text",
    ("Run", "stderr"): "text",
    ("Run", "exit_code"): "integer",
    ("Run", "statuses"): "integer list list",
    ("Run", "fuel_used"): "integer",
    ("Run", "saved"): "SavedStream | SavedBlock list",
    ("SavedStream", "stream"): "text",
    ("SavedStream", "path"): "text",
    ("SavedStream", "characters_removed"): "integer",
    ("SavedStream", "rows_remaining"): "integer",
    ("SavedBlock", "index"): "integer",
    ("SavedBlock", "media_type"): "text",
    ("SavedBlock", "bytes"): "integer",
    ("SavedBlock", "path"): "text",
    ("Run", "(extras)"): "free-form",
    ("ResultError", "kind"): "text",
    ("ResultError", "message"): "text",
    ("ResultError", "severity"): "text",
    ("ResultError", "path"): "text",
    ("ResultError", "source"): "text",
    ("ResultError", "data"): "free-form",
    ("ResultError", "retryable"): "boolean",
    ("ResultError", "(extras)"): "free-form",
    ("GrepLine", "number"): "integer",
    ("GrepLine", "start"): "integer",
    ("GrepLine", "end"): "integer",
    ("GrepLine", "content"): "text",
    ("SearchRegion", "start"): "integer",
    ("SearchRegion", "end"): "integer",
    ("SearchRegion", "score"): "float",
    ("SearchRegion", "content"): "text",
    ("SearchRegion", "preview"): "text",
    ("SearchRegion", "preview_start"): "integer",
    ("SearchRegion", "preview_end"): "integer",
}


class _Complex(BaseModel):
    ratio: complex


class _TwoRules(BaseModel):
    either: int | str


class _Ratios(BaseModel):
    ratios: list[float]


class _Stamps(BaseModel):
    stamps: tuple[tuple[datetime, ...], ...]


class _Numbers(BaseModel):
    counts: list[int]
    nested: tuple[tuple[int, ...], ...]
    names: frozenset[str]


def test_the_codec_has_a_rule_for_every_field_an_answer_can_carry() -> None:
    """Breaks for a field added to the models of any verb's answer, or retyped, until the codec is read for it."""
    rules: dict[tuple[str, str], str] = {}
    for answer in set(ANSWERS.values()):
        rules |= answer_rules(answer)
    assert rules == _RULES
    # A list holds what JSON gives back as itself; a float or a datetime in one has no place to be recorded.
    listed = {("_Numbers", "counts"): "integer list", ("_Numbers", "nested"): "integer list list"}
    assert answer_rules(_Numbers) == listed | {("_Numbers", "names"): "text list"}
    for model, field in ((_Complex, "ratio"), (_TwoRules, "either"), (_Ratios, "ratios"), (_Stamps, "stamps")):
        with pytest.raises(TypeError, match=rf"{model.__name__}\.{field}"):
            answer_rules(model)


async def test_a_stored_answer_reads_back_as_its_verbs_type() -> None:
    """Breaks if a stored answer is read by a type that does not name its row, or by another verb's type."""
    seen: set[str] = set()
    rows_seen: set[type] = set()
    for label, answer in await _lawful_answers():
        [op] = answer.ops
        seen.add(op)
        back = decode_answer(op, [(0, encode_answer(answer))])
        assert back is not None, label
        assert type(back) is ANSWERS[op] is type(answer), label
        assert isinstance(back, Rows | Grants) and same_answer(answer, back), label
        # The rows first returned and the rows read back are of the verb's own row, never another's.
        first = (answer.grants or ()) if isinstance(answer, Grants) else answer.rows
        kept = (back.grants or ()) if isinstance(back, Grants) else back.rows
        assert [type(row) for row in first] == [KEYED_ROWS[op]] * len(first), label
        assert [type(row) for row in kept] == [KEYED_ROWS[op]] * len(first), label
        rows_seen.update(type(row) for row in kept)
        if isinstance(back, Grants):
            # A grant's answer holds nothing as an extra, and the time of a grant written is a datetime.
            assert not back.model_extra, label
            stamps = [type(grant.granted_at) for grant in back.grants or ()]
            assert stamps == [datetime if op == "grant" else type(None)] * len(first), label
    assert seen == KEYED_OPS == set(KEYED_ROWS)
    assert rows_seen >= {Change, EdgeChange, Grant}
    # Read as an unparametrized Rows, the same record's rows hold a path alone: the verb's type is the reader.
    _label, written = (await _lawful_answers())[0]
    bare = Rows.model_validate_json(written.model_dump_json())
    assert [type(row) for row in bare.rows] == [Row] and set(Row.model_fields) == {"path"}
    assert decode_answer("cli", [(0, encode_answer(written))]) is None
    assert decode_answer("no such verb", [(0, encode_answer(written))]) is None


# ---------------------------------------------------------------------------
# replay_hours
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("hours", [True, 1.5, -1, 10**12])
def test_replay_hours_is_checked_at_construction(hours: object, tmp_path: pathlib.Path) -> None:
    """Breaks if a bool, a fraction, a negative or an expiry past what a datetime holds is taken."""
    with pytest.raises(ValueError, match="replay_hours"):
        checked_replay_hours(hours)
    builders: list[Callable[[], object]] = [
        lambda: DatabaseStorage(url=_url(tmp_path), replay_hours=hours),  # ty: ignore[invalid-argument-type]
        lambda: SQLiteStorage(path=tmp_path / "s.db", replay_hours=hours),  # ty: ignore[invalid-argument-type]
        lambda: PostgresStorage(url="postgresql+asyncpg://u@h/d", replay_hours=hours),  # ty: ignore[invalid-argument-type]
        lambda: InMemoryStorage(replay_hours=hours),  # ty: ignore[invalid-argument-type]
    ]
    for build in builders:
        with pytest.raises(ValueError, match="replay_hours"):
            build()


async def test_every_constructor_hands_its_replay_hours_on(tmp_path: pathlib.Path) -> None:
    """Breaks if a subclass drops ``replay_hours`` on its way to ``DatabaseStorage``."""
    assert checked_replay_hours(24) == 24 and checked_replay_hours(0) == 0
    built = [
        DatabaseStorage(url=_url(tmp_path), replay_hours=3),
        SQLiteStorage(path=tmp_path / "s.db", replay_hours=3),
        PostgresStorage(url="postgresql+asyncpg://u@h/d", replay_hours=3),
        InMemoryStorage(replay_hours=3),
    ]
    try:
        assert [storage._replays.hours for storage in built] == [3, 3, 3, 3]
        assert DatabaseStorage(url=_url(tmp_path))._replays.hours == 24
    finally:
        for storage in built:
            await storage.close()


# ---------------------------------------------------------------------------
# A damaged answer, and an answer that cannot be kept
# ---------------------------------------------------------------------------


def _damage(pages: Any, rows: list[Any], case: str) -> list[Any]:
    """The statements that damage one kept answer's pages, *rows* in page order, as each case names."""
    answer_id, last = rows[0].answer_id, rows[-1]
    where = pages.c.answer_id == answer_id
    if case == "first-page-deleted":
        return [delete(pages).where(where, pages.c.page == 0)]
    if case == "interior-page-deleted":
        return [delete(pages).where(where, pages.c.page == 1)]
    if case == "last-page-deleted":
        return [delete(pages).where(where, pages.c.page == last.page)]
    if case == "bytes-replaced":
        return [update(pages).where(where, pages.c.page == 1).values(payload=b"\x00" * 16)]
    if case == "byte-appended":
        return [update(pages).where(where, pages.c.page == last.page).values(payload=last.payload + b"\x00")]
    packed = zlib.decompress(b"".join(row.payload for row in rows)).replace(b'"format":4', b'"format":5', 1)
    return [
        delete(pages).where(where),
        insert(pages).values(
            answer_id=answer_id, page=0, expires_at=rows[0].expires_at, payload=zlib.compress(packed, 1)
        ),
    ]


_ANSWER = '{"ops":["write"],"rows":[],"errors":[]}'
_OLD_ANSWER = '{"ops":["write"],"observations":[],"errors":[]}'
_NO_PLACES = '{"datetimes":[],"floats":[]}'
_BAD_RECORDS = {
    "no result": f'{{"format":4,"places":{_NO_PLACES},"answer":{_ANSWER}}}',
    "a float spelled as a number": (
        f'{{"format":4,"places":{{"datetimes":[],"floats":[[["ops",0],"1.5"]]}},"result":{_ANSWER}}}'
    ),
    "a datetime in a declared field": (
        f'{{"format":4,"places":{{"datetimes":[["next_after"]],"floats":[]}},"result":{_ANSWER}}}'
    ),
    "another op": f'{{"format":4,"places":{_NO_PLACES},"result":{_ANSWER.replace("write", "edit")}}}',
    "a failure": (
        f'{{"format":4,"places":{_NO_PLACES},"result":'
        '{"ops":["write"],"errors":[{"kind":"vfs.internal","message":"m","severity":"error"}]}}'
    ),
    "the first format": f'{{"format":1,"places":{_NO_PLACES},"result":{_OLD_ANSWER}}}',
    "the first format's shape under this format": f'{{"format":4,"places":{_NO_PLACES},"result":{_OLD_ANSWER}}}',
    "this shape under the first format": f'{{"format":1,"places":{_NO_PLACES},"result":{_ANSWER}}}',
    "the second format": f'{{"format":2,"places":{_NO_PLACES},"result":{_ANSWER}}}',
    "the format before this one": f'{{"format":3,"places":{_NO_PLACES},"result":{_ANSWER}}}',
}


@pytest.mark.parametrize("record", _BAD_RECORDS.values(), ids=_BAD_RECORDS)
def test_a_record_out_of_the_codecs_layout_decodes_to_nothing(record: str) -> None:
    """Breaks if a record the encoder cannot have written is served as an answer of the op that asks for it."""
    assert decode_answer("write", [(0, zlib.compress(record.encode(), 1))]) is None
    good = f'{{"format":4,"places":{_NO_PLACES},"result":{_ANSWER}}}'
    assert decode_answer("write", [(0, zlib.compress(good.encode(), 1))]) is not None


_DAMAGES = [
    "first-page-deleted",
    "interior-page-deleted",
    "last-page-deleted",
    "bytes-replaced",
    "byte-appended",
    "format-5",
]
_DAMAGED = (
    "the answer kept for this request_key is damaged; the first send committed its change, "
    "so the call must not be sent again under a new key"
)


# What a row of the first two formats held beside an entry's facts: a hit's fields and an edge's, on every row.
_EARLIER_ROW_FIELDS = (
    "edge_type",
    "edge_target",
    "edge_weight",
    "edge_distance",
    "score",
    "matches",
    "in_degree",
    "out_degree",
    "depth",
)
# Each earlier format, with the name its record held the rows under and what a row held beside a change's fields.
_EARLIER_FORMATS = [
    pytest.param(1, "observations", _EARLIER_ROW_FIELDS, id="format-1"),
    pytest.param(2, "rows", _EARLIER_ROW_FIELDS, id="format-2"),
    pytest.param(3, "rows", (), id="format-3"),
]


@pytest.mark.parametrize(("number", "held", "beside"), _EARLIER_FORMATS)
@pytest.mark.parametrize("env_var", LEGS)
async def test_a_record_of_the_old_format_is_refused_and_changes_nothing(
    env_var: str | None, number: int, held: str, beside: tuple[str, ...], tmp_path: pathlib.Path
) -> None:
    """Breaks if an answer kept in a format before this one is served, read as empty, or run again."""
    async with _storage(env_var, tmp_path) as storage:
        pages = storage._host.tables.replay_pages
        entries = [_file("/kept.txt", "one\n")]
        first = await storage.write(entries=entries, request_key=KEY, authority=ALICE)
        assert first.success
        [head] = [row for row in await heads(storage) if row["request_id"] == request_id_of(ALICE, KEY)]
        # The record the codec wrote in that format: the same answer, each row with that format's fields and its status.
        fields = {**dict.fromkeys(beside), **first.rows[0].model_dump(mode="json"), "status": "created"}
        result = f'{{"ops":["write"],"{held}":[{json.dumps(fields)}],"errors":[]}}'
        old = f'{{"format":{number},"places":{_NO_PLACES},"result":{result}}}'
        async with storage._host.session_factory() as session:
            await begin_as_writer(session)
            where = pages.c.answer_id == head["answer_id"]
            await session.execute(update(pages).where(where).values(payload=zlib.compress(old.encode(), 1)))
            await session.commit()
        before = await answer_rows(storage)
        statements = recorded(storage)
        again = await storage.write(entries=entries, request_key=KEY, authority=ALICE)
        [error] = again.errors
        assert (again.success, error.kind, len(again.rows)) == (False, ErrorKind.internal, 0)
        assert error.message.endswith(_DAMAGED)
        assert "the first send committed" in error.message and "new key" in error.message
        assert counted(statements) == ["SELECT"], statements
        assert await answer_rows(storage) == before
        [kept] = (await storage.stat(path=Path("/kept.txt"), authority=ALICE)).rows
        assert kept.version == first.rows[0].version


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_damaged_answer_is_internal_and_runs_nothing(
    env_var: str | None, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if a damaged answer is served, or answered by running the call again."""
    monkeypatch.setattr(replays_module, "ANSWER_PAGE_BYTES", 64)
    async with _storage(env_var, tmp_path) as storage:
        pages = storage._host.tables.replay_pages
        for number, case in enumerate(_DAMAGES):
            key, entries = f"k{number}", [_file(f"/f{number}-{i}.txt", f"body {i}\n") for i in range(4)]
            statements = recorded(storage)
            first = await storage.write(entries=entries, request_key=key, authority=ALICE)
            assert first.success
            inserts = [s for s in statements if s.startswith("INSERT") and "vfs_replay_pages" in s]
            [head] = [row for row in await heads(storage) if row["request_id"] == request_id_of(ALICE, key)]
            async with storage._host.session_factory() as session:
                await begin_as_writer(session)
                rows = (
                    await session.execute(
                        select(pages.c.answer_id, pages.c.page, pages.c.payload, pages.c.expires_at)
                        .where(pages.c.answer_id == head["answer_id"])
                        .order_by(pages.c.page)
                    )
                ).all()
                assert len(rows) >= 3 and len(inserts) == len(rows), case
                for statement in _damage(pages, list(rows), case):
                    await session.execute(statement)
                await session.commit()
            before = await answer_rows(storage)
            statements = recorded(storage)
            again = await storage.write(entries=entries, request_key=key, authority=ALICE)
            [error] = again.errors
            assert (error.kind, error.path) == (ErrorKind.internal, None), case
            assert error.message.endswith(_DAMAGED), case
            assert counted(statements) == ["SELECT"], (case, statements)
            assert await answer_rows(storage) == before, case


@pytest.mark.parametrize("env_var", LEGS)
async def test_an_answer_that_cannot_be_kept_rolls_the_change_back(
    env_var: str | None, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if a change lands with no answer kept, or a claim lands with no change."""
    encode = replays_module.encode_answer
    monkeypatch.setattr(replays_module, "encode_answer", lambda result: encode(result.model_copy(update={"odd": (1,)})))
    async with _storage(env_var, tmp_path) as storage:
        call: dict[str, Any] = {"entries": [_file("/a.txt", "a\n")], "request_key": KEY, "authority": ALICE}
        refused = await storage.write(**call)
        [error] = refused.errors
        assert (error.kind, error.retryable, error.path) == (ErrorKind.internal, False, None)
        assert error.message.endswith('the answer to this call could not be kept: tuple at ["odd"]')
        assert await answer_rows(storage) == (0, 0)
        assert [e.kind for e in (await storage.stat(path=Path("/a.txt"))).errors] == [ErrorKind.not_found]
        monkeypatch.setattr(replays_module, "encode_answer", encode)
        assert (await storage.write(**call)).success
        assert [e.kind for e in (await storage.write(**call)).errors] == [ErrorKind.replayed]


# ---------------------------------------------------------------------------
# Two sends of one key
# ---------------------------------------------------------------------------


def _profile_with(storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch, **fields: Any) -> None:
    """*storage*'s profile with *fields* replaced, for the rest of the test."""
    monkeypatch.setattr(storage._host, "_profile", dataclasses.replace(storage._host.profile, **fields))


def _begins(storage: DatabaseStorage) -> list[str]:
    """Every ``BEGIN IMMEDIATE`` *storage* sends from now on."""
    sent: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if statement.startswith("BEGIN IMMEDIATE"):
            sent.append(statement)

    return sent


async def _until_the_second_waits(
    storage: DatabaseStorage,
    second: asyncio.Future[Rows[Change]],
    writer: Seam,
    claim: Seam,
    begins: list[str],
    seen: int,
) -> None:
    """Return once the second send waits where its engine holds it: SQLite's writer lock, or Postgres's claim."""
    if storage._host.profile.name == "sqlite":
        await _until(lambda: writer.calls == 2 and len(begins) > seen)
    else:
        await _until(lambda: claim.calls == 2)
        await until_a_call_waits_on_a_lock(storage, second)


@pytest.mark.parametrize("case", ["first-commits", "first-fails", "expired-head"])
@pytest.mark.parametrize("env_var", LEGS)
async def test_two_sends_of_one_key_at_once_apply_once(
    env_var: str | None, case: str, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks with the claim made a no-op: the second's lookup missed, so it runs its body and appends twice."""
    async with _storage(env_var, tmp_path) as storage:
        if env_var:
            _profile_with(storage, monkeypatch, claim_lock_wait_ms=30_000)
        assert (await storage.write(entries=[_file("/f.txt", "head\n")])).success
        expected = "head\ntail\n"
        if case == "expired-head":
            assert (await _append(storage)).success
            [head] = await heads(storage)
            storage._replays._clock = lambda: head["expires_at"]
            expected = "head\ntail\ntail\n"
        writer = Seam("replay:before-writer")
        claim = Seam("replay:before-claim")
        claimed = Seam("replay:after-claim", hold=(1,))
        body = Seam("write:before-apply", raising={1: OSError("the body failed")} if case == "first-fails" else None)
        begins = _begins(storage)
        async with AsyncExitStack() as stack:
            _installed(stack, writer, claim, claimed, body)
            first = _started(stack, _append(storage), claimed)
            await asyncio.wait_for(claimed.reached.wait(), DEADLINE)
            seen = len(begins)
            second = _started(stack, _append(storage), claimed)
            await _until_the_second_waits(storage, second, writer, claim, begins, seen)
            claimed.release.set()
            one, two = await asyncio.wait_for(asyncio.gather(first, second), DEADLINE)
        assert claim.calls == 2
        content = (await storage.read(path=Path("/f.txt"))).one().content
        if case == "first-fails":
            assert [e.kind for e in one.errors] == [ErrorKind.unavailable]
            assert two.success and not two.errors
            assert (claimed.calls, body.calls, content) == (2, 2, expected)
            return
        assert (claimed.calls, body.calls, content) == (1, 1, expected)
        plain, [_mark] = replayed_apart(two)
        assert same_answer(one, plain)


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_second_send_waits_its_bound_then_answers_conflict(
    env_var: str | None, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if a second send waits without bound, runs its body, or a timed-out claim is run again."""
    async with _storage(env_var, tmp_path) as storage:
        assert (await storage.write(entries=[_file("/f.txt", "head\n")])).success
        if env_var:
            _profile_with(storage, monkeypatch, claim_lock_wait_ms=50)
        claimed = Seam("replay:after-claim", hold=(1,))
        async with AsyncExitStack() as stack:
            _installed(stack, claimed)
            first = _started(stack, _append(storage), claimed)
            await asyncio.wait_for(claimed.reached.wait(), DEADLINE)
            if not env_var:
                options = backend_module.topology_execution_options
                capped = lambda profile: {**options(profile), BUSY_TIMEOUT_CAP: 50}  # noqa: E731
                monkeypatch.setattr(backend_module, "topology_execution_options", capped)
            writer, claim = Seam("replay:before-writer"), Seam("replay:before-claim")
            _installed(stack, writer, claim)
            second = await asyncio.wait_for(_append(storage), DEADLINE)
            [error] = second.errors
            assert (error.kind, error.retryable, error.path) == (ErrorKind.conflict, True, None)
            if env_var:
                assert error.message.endswith("write request_key: another send of this request_key is still running")
                assert (writer.calls, claim.calls) == (1, 1)
                assert "55P03" not in POSTGRESQL.retryable_sqlstates
            else:
                assert error.message.endswith("a retryable engine conflict outlived 4 attempts")
                assert (writer.calls, claim.calls) == (4, 0)
            monkeypatch.undo()
            claimed.release.set()
            assert (await asyncio.wait_for(first, DEADLINE)).success
        assert (await storage.read(path=Path("/f.txt"))).one().content == "head\ntail\n"
        assert [e.kind for e in (await _append(storage)).errors] == [ErrorKind.replayed]


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_claim_that_fails_otherwise_is_not_answered_as_a_running_send(
    env_var: str | None, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if an engine error from the claim other than a lock wait is answered as another send running."""

    async def failing(session: Any, statement: Any) -> int:
        raise DBAPIError("claim", {}, OSError("the disk went away"))

    async with _storage(env_var, tmp_path) as storage:
        monkeypatch.setattr(storage._replays, "_claimed", failing)
        result = await storage.write(entries=[_file("/a.txt", "a")], request_key=KEY, authority=ALICE)
        [error] = result.errors
        assert (error.kind, error.retryable) == (ErrorKind.unavailable, True)
        assert error.message.endswith("write failed: the disk went away")
        assert await answer_rows(storage) == (0, 0)


async def test_a_malformed_key_sent_to_the_storage_is_refused_before_any_statement(tmp_path: pathlib.Path) -> None:
    """Breaks if a storage called past the router takes a key the router would refuse."""
    async with _storage(None, tmp_path) as storage:
        statements = recorded(storage)
        written = await storage.write(entries=[_file("/a.txt", "a")], request_key="a b", authority=ALICE)
        made = await storage.mkdir(path=Path("/m"), request_key="", authority=ALICE)
        for op, result in (("write", written), ("mkdir", made)):
            [error] = result.errors
            assert (error.kind, error.path) == (ErrorKind.invalid, None)
            assert f"{op} request_key " in error.message
        assert counted(statements) == []


async def test_a_write_whose_key_is_refused_measures_nothing(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if a write measures its entries, a whole batch's work, before refusing its key."""
    measured: list[int] = []
    measure = backend_module.measured_entries

    async def counting(entries: list[Entry], pool: Any) -> Any:
        measured.append(len(entries))
        return await measure(entries, pool)

    monkeypatch.setattr(backend_module, "measured_entries", counting)
    keeps_none = tmp_path / "keeps-none"
    keeps_none.mkdir()
    async with _storage(None, tmp_path) as storage, _storage(None, keeps_none, replay_hours=0) as unkept:
        for target, request_key, authority, kind in (
            (storage, "a b", ALICE, ErrorKind.invalid),
            (storage, KEY, Authority.anonymous(), ErrorKind.invalid),
            (unkept, KEY, ALICE, ErrorKind.unsupported),
        ):
            refused = await target.write(entries=[_file("/a.txt", "a")], request_key=request_key, authority=authority)
            assert [e.kind for e in refused.errors] == [kind]
        assert measured == []


# The probe's own spelling differs from the claim's, so counting the claim's statements never counts a probe.
_SETTING = text("SHOW lock_timeout")
_AROUND_THE_CLAIM = ("current_setting('lock_timeout')", "SET LOCAL lock_timeout", "set_config('lock_timeout'")


@pytest.mark.parametrize("host_value", [None, "7s"])
@pytest.mark.parametrize("env_var", DRIVER_LEGS)
async def test_the_claims_lock_wait_ends_with_the_claim(
    env_var: str, host_value: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if the claim's ``lock_timeout`` leaks to the body or the pooled connection, or a host's value is lost."""
    async with server_storage(env_var, engine_arguments={"pool_size": 1, "max_overflow": 0}) as storage:
        if host_value is not None:

            @event.listens_for(storage._host.engine.sync_engine, "connect")
            def setting(dbapi_connection, _record) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute(f"SET lock_timeout = '{host_value}'")
                cursor.close()
                dbapi_connection.commit()  # the pool's rollback would undo a SET left in the driver's transaction

            await storage._host.engine.dispose()  # a connection opened before the listener never set it
        assert (await storage.first_touch()).success

        async def setting_now() -> str:
            async with storage._host.engine.connect() as connection:
                return (await connection.execute(_SETTING)).scalar_one()

        prior = await setting_now()
        assert prior == (host_value or "0")
        in_body, at_claim = await _settings_seen(storage, monkeypatch)
        statements = recorded(storage)
        assert (await storage.write(entries=[_file("/a.txt", "a")], request_key="a", authority=ALICE)).success
        assert (in_body, at_claim) == ([prior], ["1s"])
        assert [sum(marker in s for s in statements) for marker in _AROUND_THE_CLAIM] == [1, 1, 1]
        assert await setting_now() == prior
        for keyless_or_hit in (
            storage.write(entries=[_file("/a.txt", "a")], request_key="a", authority=ALICE),
            storage.write(entries=[_file("/b.txt", "b")], authority=ALICE),
        ):
            statements = recorded(storage)
            assert (await keyless_or_hit).success
            assert [sum(marker in s for s in statements) for marker in _AROUND_THE_CLAIM] == [0, 0, 0]
        failing = Seam("write:before-apply", raising={1: OSError("the body failed")})
        with seams.installed(failing.name, failing):
            assert not (await storage.write(entries=[_file("/c.txt", "c")], request_key="c", authority=ALICE)).success
        assert await setting_now() == prior
        rival = sibling(env_var, storage)
        held = Seam("replay:after-claim", hold=(1,))
        try:
            _profile_with(storage, monkeypatch, claim_lock_wait_ms=50)
            async with AsyncExitStack() as stack:
                _installed(stack, held)
                first = _started(
                    stack, rival.write(entries=[_file("/d.txt", "d")], request_key="d", authority=ALICE), held
                )
                await asyncio.wait_for(held.reached.wait(), DEADLINE)
                refused = await storage.write(entries=[_file("/d.txt", "d")], request_key="d", authority=ALICE)
                assert [e.kind for e in refused.errors] == [ErrorKind.conflict]
                held.release.set()
                assert (await asyncio.wait_for(first, DEADLINE)).success
            assert await setting_now() == prior
        finally:
            await rival.close()


async def _settings_seen(storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch) -> tuple[list[str], list[str]]:
    """The ``lock_timeout`` each body of a write reads, and each claim reads just before it runs, from now on."""
    in_body: list[str] = []
    at_claim: list[str] = []
    write_rows, claimed = backend_module.write_rows, storage._replays._claimed

    async def body(session: Any, *args: Any, **kwargs: Any) -> Rows[Change]:
        in_body.append((await session.execute(_SETTING)).scalar_one())
        return await write_rows(session, *args, **kwargs)

    async def claim(session: Any, *args: Any, **kwargs: Any) -> int:
        at_claim.append((await session.execute(_SETTING)).scalar_one())
        return await claimed(session, *args, **kwargs)

    monkeypatch.setattr(backend_module, "write_rows", body)
    monkeypatch.setattr(storage._replays, "_claimed", claim)
    return in_body, at_claim


@pytest.mark.parametrize("env_var", LEGS)
async def test_a_hit_reads_beside_a_held_writer(env_var: str | None, tmp_path: pathlib.Path) -> None:
    """Breaks if a resend's lookup waits for the writer lock, as one inside the writer's transaction would."""
    async with _storage(env_var, tmp_path) as storage:
        assert (await storage.write(entries=[_file("/a.txt", "a")], request_key=KEY, authority=ALICE)).success
        held = Seam("mutate:before-commit", hold=(1,))
        async with AsyncExitStack() as stack:
            _installed(stack, held)
            writer = _started(stack, storage.write(entries=[_file("/b.txt", "b")], authority=BOB), held)
            await asyncio.wait_for(held.reached.wait(), DEADLINE)
            statements = recorded(storage)
            hit = await asyncio.wait_for(
                storage.write(entries=[_file("/a.txt", "a")], request_key=KEY, authority=ALICE), DEADLINE
            )
            assert [e.kind for e in hit.errors] == [ErrorKind.replayed]
            assert counted(statements) == ["SELECT"]
            assert not writer.done()
            held.release.set()
            assert (await asyncio.wait_for(writer, DEADLINE)).success


@pytest.mark.parametrize("env_var", DRIVER_LEGS)
async def test_a_claim_holds_only_its_own_key(env_var: str) -> None:
    """Breaks if a claim takes a lock any call but a send of its own key needs."""
    async with server_storage(env_var) as storage:
        assert (await storage.write(entries=[_file("/other.txt", "o")])).success
        held = Seam("replay:after-claim", hold=(1,))
        async with AsyncExitStack() as stack:
            _installed(stack, held)
            batch = [_file(f"/batch/f{i:04}.txt", f"{i}") for i in range(1_000)]
            first = _started(stack, storage.write(entries=batch, parents=True, request_key=KEY, authority=ALICE), held)
            await asyncio.wait_for(held.reached.wait(), DEADLINE)
            beside = [
                storage.read(path=Path("/other.txt")),
                storage.write(entries=[_file("/other.txt", "o2")], authority=BOB),
                storage.write(entries=[_file("/third.txt", "t")], request_key="another", authority=ALICE),
            ]
            for call in beside:
                assert (await asyncio.wait_for(call, DEADLINE)).success
            assert not first.done()
            held.release.set()
            assert (await asyncio.wait_for(first, DEADLINE)).success


# ---------------------------------------------------------------------------
# The claim and the lookup on the Postgres profile, through a session double
# ---------------------------------------------------------------------------


class _LockNotAvailableError(Exception):
    sqlstate = "55P03"


class _Answer:
    """A statement's answer as the double scripts it."""

    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalar_one(self) -> Any:
        return self._rows[0]

    def all(self) -> list[Any]:
        return self._rows


class _PostgresSession:
    """A session on the Postgres profile: each statement compiled for Postgres and kept, each answer scripted.

    *claimed* is the rows the claim returns, or the error it raises; the setting read answers ``5s``.
    """

    def __init__(self, claimed: int | BaseException = 1) -> None:
        self.statements: list[str] = []
        self.parameters: list[Any] = []
        self.options: list[dict[str, Any]] = []
        self.info: dict[str, Any] = {}
        self._claimed = claimed

    async def __aenter__(self) -> _PostgresSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def connection(self, execution_options: dict[str, Any]) -> None:
        self.options.append(execution_options)

    async def execute(self, statement: Any, parameters: Any = None) -> _Answer:
        sql = str(statement.compile(dialect=postgresql.dialect()))
        self.statements.append(sql)
        self.parameters.append(parameters)
        if sql.startswith("SELECT current_setting"):
            return _Answer(["5s"])
        if sql.startswith(("INSERT INTO vfs_replays ", "UPDATE vfs_replays ")):
            if isinstance(self._claimed, BaseException):
                raise self._claimed
            return _Answer([("id",)] * self._claimed)
        return _Answer([])


def _on_postgres(session: _PostgresSession) -> ReplayStore:
    host = SimpleNamespace(tables=build_vfs_tables(), profile=POSTGRESQL, tuned=True, session_factory=lambda: session)
    return ReplayStore(cast("Any", host), 24)


_CALL = KeyedCall("write", "r" * 64, "f" * 64, Rows[Change])
_NOW = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize("seen", [None, "an-expired-answer"], ids=["insert", "renewal"])
async def test_a_claim_on_postgres_is_bounded_proven_by_its_row_and_puts_the_setting_back(seen: str | None) -> None:
    """Breaks if the claim drops its bound, trusts a driver's rowcount, or leaves the host's setting changed."""
    session = _PostgresSession()
    assert await _on_postgres(session).claim(cast("Any", session), replays_module._Miss(_CALL, _NOW, seen)) is None
    reading, bound, claim, restore = session.statements
    assert (reading, bound) == ("SELECT current_setting('lock_timeout')", "SET LOCAL lock_timeout = '1000ms'")
    assert claim.startswith("INSERT INTO vfs_replays " if seen is None else "UPDATE vfs_replays ")
    assert claim.endswith("RETURNING vfs_replays.request_id")
    assert ("ON CONFLICT (request_id) DO NOTHING" in claim) is (seen is None)
    assert restore.startswith("SELECT set_config('lock_timeout', ") and session.parameters[3] == {"prior": "5s"}
    # Put back for the transaction alone: a session-wide write would outlive the claim on a pooled connection.
    assert restore.endswith(", true)")
    lost = _PostgresSession(claimed=0)
    with pytest.raises(StaleSnapshot):
        await _on_postgres(lost).claim(cast("Any", lost), replays_module._Miss(_CALL, _NOW, seen))


async def test_a_claim_on_postgres_that_waits_out_its_bound_answers_a_retryable_conflict() -> None:
    """Breaks if a claim's ``55P03`` is raised, retried, or answered as anything but a send still running."""
    session = _PostgresSession(claimed=DBAPIError("claim", {}, _LockNotAvailableError()))
    answer = await _on_postgres(session).claim(cast("Any", session), replays_module._Miss(_CALL, _NOW, None))
    assert answer is not None
    [error] = answer.errors
    assert (error.kind, error.retryable, error.path) == (ErrorKind.conflict, True, None)
    assert error.message.endswith("write request_key: another send of this request_key is still running")
    assert len(session.statements) == 3 and replays_module._CLAIM_KEY not in session.info


async def test_a_lookup_on_postgres_reads_at_the_profiles_isolation() -> None:
    """Breaks if the lookup reads outside the snapshot level every Postgres op connection is pinned to."""
    session = _PostgresSession()
    missed = await _on_postgres(session).lookup(_CALL)
    assert isinstance(missed, replays_module._Miss) and missed.seen is None
    assert session.options == [{"isolation_level": "REPEATABLE READ"}]
    [lookup] = session.statements
    assert lookup.startswith("SELECT vfs_replays.answer_id")


async def test_a_claim_that_answers_ends_the_call_with_its_answer(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if a claim's answer, another send still running, is dropped and the body runs anyway."""
    detail = "write request_key: another send of this request_key is still running"
    running = Rows[Change](ops=("write",), errors=[classified(ErrorKind.conflict, detail=detail, retryable=True)])

    async def answering(session: Any, miss: Any) -> Rows[Change]:
        return running

    async with _storage(None, tmp_path) as storage:
        monkeypatch.setattr(storage._replays, "claim", answering)
        body = Seam("write:before-apply")
        with seams.installed(body.name, body):
            answered = await storage.write(entries=[_file("/a.txt", "a")], request_key=KEY, authority=ALICE)
        assert answered.errors == running.errors and body.calls == 0
        assert await answer_rows(storage) == (0, 0)
        assert [e.kind for e in (await storage.stat(path=Path("/a.txt"))).errors] == [ErrorKind.not_found]


# ---------------------------------------------------------------------------
# The retention pass
# ---------------------------------------------------------------------------


async def _plant(storage: DatabaseStorage, count: int, expires_at: datetime, *, with_heads: bool = True) -> list[str]:
    """*count* answers of one page that expire at *expires_at*, with no head naming them unless *with_heads*."""
    tables = storage._host.tables
    answers = [str(ULID()) for _ in range(count)]
    head_rows = [
        {
            "request_id": f"{index:064x}",
            "answer_id": answer,
            "op": "write",
            "fingerprint": "0" * 64,
            "created_at": expires_at - timedelta(hours=24),
            "expires_at": expires_at,
        }
        for index, answer in enumerate(answers)
    ]
    page_rows = [{"answer_id": answer, "page": 0, "expires_at": expires_at, "payload": b"x"} for answer in answers]
    async with storage._host.session_factory() as session:
        for start in range(0, count, 2_000):
            if with_heads:
                await session.execute(insert(tables.replays), head_rows[start : start + 2_000])
            await session.execute(insert(tables.replay_pages), page_rows[start : start + 2_000])
        await session.commit()
    return answers


def _deletes(storage: DatabaseStorage) -> list[str]:
    """``heads`` or ``pages`` for every delete of a kept answer *storage* sends from now on, in order."""
    sent: list[str] = []

    @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if statement.startswith("DELETE FROM") and "vfs_replay" in statement.split("WHERE")[0]:
            sent.append("pages" if "vfs_replay_pages" in statement.split("WHERE")[0] else "heads")

    return sent


@pytest.mark.parametrize("env_var", LEGS)
async def test_the_retention_pass_removes_expired_answers_in_chunks(
    env_var: str | None, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if the pass removes a live answer, a page a head names, or takes more than one chunk a statement."""
    monkeypatch.setattr(replays_module, "REPLAY_RECLAIM_ROWS", 1_000)
    cutoff = datetime.now(UTC).replace(microsecond=0) + timedelta(days=30)
    async with _storage(env_var, tmp_path) as storage:
        replays = storage._replays
        await _plant(storage, 10_000, cutoff - timedelta(hours=1))
        replays._clock = lambda: cutoff - timedelta(hours=48)
        renewed: dict[str, Any] = {"entries": [_file("/r.txt", "r")], "request_key": "renewed", "authority": ALICE}
        assert (await storage.write(**renewed)).success
        replays._clock = lambda: cutoff - timedelta(hours=24)
        assert (await storage.write(entries=[_file("/c.txt", "c")], request_key="at-cutoff", authority=ALICE)).success
        replays._clock = lambda: cutoff - timedelta(hours=1)
        for number in range(3):
            live: dict[str, Any] = {
                "entries": [_file(f"/l{number}.txt", "l")],
                "request_key": f"live-{number}",
                "authority": ALICE,
            }
            assert (await storage.write(**live)).success
        assert (await storage.write(**renewed)).success
        assert (await answer_rows(storage)) == (10_005, 10_006)
        replays._clock = lambda: cutoff
        deletes = _deletes(storage)
        await storage.destroy(path=Path(f"{TRASH_ROOT}/r.txt"), authority=SYSTEM)
        assert (await storage.set_posture(path=Path("/"), posture="read")).success
        assert not (await storage.destroy(path=TRASH, authority=ALICE)).success
        assert deletes == [] and await answer_rows(storage) == (10_005, 10_006)
        assert (await storage.set_posture(path=Path("/"), posture="read_write")).success
        chunk = Seam("replay:reclaim-chunk")
        with seams.installed(chunk.name, chunk):
            passed = await storage.destroy(path=TRASH, authority=SYSTEM)
        assert passed.success and not passed.errors
        assert deletes == ["heads"] * 11 + ["pages"] * 11
        assert chunk.calls == 22
        left = await heads(storage)
        assert sorted(row["request_id"] for row in left) == sorted(
            request_id_of(ALICE, key) for key in ("renewed", "live-0", "live-1", "live-2")
        )
        assert await answer_rows(storage) == (4, 4)
        await _plant(storage, 3_000, cutoff - timedelta(hours=1), with_heads=False)
        failing = Seam("replay:reclaim-chunk", raising={4: OSError("the disk went away")})
        with seams.installed(failing.name, failing):
            partial = await storage.destroy(path=TRASH, authority=SYSTEM)
        assert partial.success is True
        [warning] = partial.errors
        assert (warning.kind, warning.severity) == (ErrorKind.unavailable, Severity.warning)
        assert "the retention pass ran, and the expired answers were not all removed: " in warning.message
        assert await answer_rows(storage) == (4, 4 + 1_000)


@pytest.mark.parametrize("env_var", DRIVER_LEGS)
async def test_the_retention_pass_skips_a_head_a_renewal_holds(env_var: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Breaks on a pass without ``SKIP LOCKED``: it waits on the renewal's row, and runs into the deadline."""
    monkeypatch.setattr(replays_module, "REPLAY_RECLAIM_ROWS", 1_000)
    async with server_storage(env_var) as storage:
        assert (await storage.first_touch()).success
        past = datetime.now(UTC) - timedelta(hours=2)
        await _plant(storage, 3_000, past - timedelta(minutes=1))
        replays = storage._replays
        now = replays._clock
        replays._clock = lambda: past - timedelta(hours=24)
        held_key: dict[str, Any] = {"entries": [_file("/k.txt", "k")], "request_key": "K", "authority": ALICE}
        assert (await storage.write(**held_key)).success
        [old] = [row for row in await heads(storage) if row["request_id"] == request_id_of(ALICE, "K")]
        replays._clock = now
        held = Seam("replay:after-claim", hold=(1,))
        waiters: list[int] = []

        async def counted_chunk() -> None:
            waiters.append(await lock_waiters(storage))

        deletes = _deletes(storage)
        async with AsyncExitStack() as stack:
            _installed(stack, held)
            stack.enter_context(seams.installed("replay:reclaim-chunk", counted_chunk))
            renewal = _started(stack, storage.write(**held_key), held)
            await asyncio.wait_for(held.reached.wait(), DEADLINE)
            passed = await asyncio.wait_for(storage.destroy(path=TRASH, authority=SYSTEM), DEADLINE)
            assert passed.success and not passed.errors
            assert waiters and set(waiters) == {0}
            assert deletes == ["heads"] * 4 + ["pages"] * 4
            assert await answer_rows(storage) == (1, 1)
            held.release.set()
            assert (await asyncio.wait_for(renewal, DEADLINE)).success
        [renewed] = await heads(storage)
        assert renewed["answer_id"] != old["answer_id"]
        assert await answer_rows(storage) == (1, 2)
        deletes.clear()
        assert (await storage.destroy(path=TRASH, authority=SYSTEM)).success
        assert deletes.count("pages") == 1 and await answer_rows(storage) == (1, 1)

        await _plant(storage, 3_000, past - timedelta(minutes=1))
        replays._clock = lambda: past - timedelta(hours=23)
        late: dict[str, Any] = {"entries": [_file("/late.txt", "l")], "request_key": "late", "authority": ALICE}
        assert (await storage.write(**late)).success
        replays._clock = now
        paused = Seam("replay:reclaim-chunk", hold=(2,))
        async with AsyncExitStack() as stack:
            _installed(stack, paused)
            reclaim = _started(stack, storage.destroy(path=TRASH, authority=SYSTEM), paused)
            await asyncio.wait_for(paused.reached.wait(), DEADLINE)
            assert (await asyncio.wait_for(storage.write(**late), DEADLINE)).success
            paused.release.set()
            assert (await asyncio.wait_for(reclaim, DEADLINE)).success
        kept = {row["request_id"] for row in await heads(storage)}
        assert request_id_of(ALICE, "late") in kept and len(kept) == 2
        assert await answer_rows(storage) == (2, 2)


async def test_lookup_replay_refuses_not_ready_and_db_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """``lookup_replay`` classifies ensure_ready refusals and storage/OS errors as the verb's answer type."""
    storage = InMemoryStorage()
    try:
        assert (await storage.first_touch()).success

        async def not_ready() -> ResultError:
            return classified(ErrorKind.backend_unavailable, detail="schema not ready")

        monkeypatch.setattr(storage._host, "ensure_ready", not_ready)
        unready = await storage.lookup_replay(MkdirCall(path=Path("/x")), request_key="k-unready", authority=ALICE)
        assert isinstance(unready, Rows)
        assert [e.kind for e in unready.errors] == [ErrorKind.backend_unavailable]
        monkeypatch.undo()

        async def broken_lookup(call: KeyedCall[Any]) -> Any:
            raise OSError("disk read failed")

        monkeypatch.setattr(storage._replays, "lookup", broken_lookup)
        failed = await storage.lookup_replay(MkdirCall(path=Path("/x")), request_key="k-io", authority=ALICE)
        assert isinstance(failed, Rows)
        assert [e.kind for e in failed.errors] == [ErrorKind.unavailable]
    finally:
        await storage.close()


# ---------------------------------------------------------------------------
# Keyless replayed move destination probes
# ---------------------------------------------------------------------------


async def test_replayed_move_probes_destinations_once_and_chained_move_probes_none(tmp_path: pathlib.Path) -> None:
    """Replayed move probes destinations in one chunked query; landed/chained moves add zero probes."""
    async with _storage(None, tmp_path) as storage:
        assert (
            await storage.write(
                entries=[_file("/a.txt", "a"), _file("/b.txt", "b"), _file("/c.txt", "c"), _file("/tomb.txt", "t")],
                authority=ALICE,
            )
        ).success
        assert (await storage.delete(path=Path("/tomb.txt"), authority=ALICE)).success

        # Landed chained move: zero destination probes (only normal move statements).
        chain_ops = [ResolvedPair(Path("/a.txt"), Path("/a1.txt")), ResolvedPair(Path("/a1.txt"), Path("/a2.txt"))]
        chain_stmts = recorded(storage)
        chained = await storage.move(operations=chain_ops, authority=SYSTEM)
        chain_sql = list(chain_stmts)
        assert chained.success is True
        assert (await storage.read(path=Path("/a2.txt"), authority=ALICE)).one().content == "a"
        assert not any("owner_id" in sql and "content_hash" in sql and " IN " in sql for sql in chain_sql)

        # Move /b.txt -> /b2.txt and /c.txt -> /c2.txt, then replay both as named caller AND system.
        moved_pairs = [ResolvedPair(Path("/b.txt"), Path("/b2.txt")), ResolvedPair(Path("/c.txt"), Path("/c2.txt"))]
        assert (await storage.move(operations=moved_pairs, authority=ALICE)).success
        b2_stat = (await storage.stat(path=Path("/b2.txt"), authority=SYSTEM)).one()
        c2_stat = (await storage.stat(path=Path("/c2.txt"), authority=SYSTEM)).one()
        for who in (ALICE, SYSTEM):
            stmts = recorded(storage)
            again = await storage.move(operations=moved_pairs, authority=who)
            assert again.success is False and len(again.errors) == 2
            probe_selects = [
                sql
                for sql in stmts
                if sql.lstrip().upper().startswith("SELECT")
                and "owner_id" in sql
                and "content_hash" in sql
                and " IN " in sql
            ]
            assert len(probe_selects) == 1, (who, probe_selects)
            for err, src, dst, stat in (
                (again.errors[0], "/b.txt", "/b2.txt", b2_stat),
                (again.errors[1], "/c.txt", "/c2.txt", c2_stat),
            ):
                assert (err.kind, err.path) == (ErrorKind.not_found, src)
                assert err.data == {
                    "vfs.target": dst,
                    "dest": {
                        "kind": "file",
                        "version": stat.version,
                        "vid": stat.vid,
                        "content_hash": stat.content_hash,
                    },
                }
                assert err.data is not None and "entry_id" not in err.data["dest"]

        # Edge cases that stay bare: dest == ROOT, ancestor miss, tombstoned dest.
        root_miss = await storage.move(operations=[ResolvedPair(Path("/missing.txt"), Path("/"))], authority=ALICE)
        assert [(e.kind, e.path, e.data) for e in root_miss.errors] == [(ErrorKind.not_found, "/missing.txt", None)]

        anc_miss = await storage.move(
            operations=[ResolvedPair(Path("/no_dir/x.txt"), Path("/b2.txt"))], authority=ALICE
        )
        assert anc_miss.errors[0].kind == ErrorKind.not_found
        assert anc_miss.errors[0].path == "/no_dir"
        assert "dest" not in (anc_miss.errors[0].data or {})

        tomb_miss = await storage.move(
            operations=[ResolvedPair(Path("/missing.txt"), Path("/tomb.txt"))], authority=ALICE
        )
        assert [(e.kind, e.path, e.data) for e in tomb_miss.errors] == [(ErrorKind.not_found, "/missing.txt", None)]

        # Intra-batch duplicate destination in copy stays bare already_exists (own entry_id).
        dup_copy = await storage.copy(
            operations=[
                ResolvedPair(Path("/b2.txt"), Path("/dup.txt")),
                ResolvedPair(Path("/c2.txt"), Path("/dup.txt")),
            ],
            authority=SYSTEM,
        )
        assert [(e.kind, e.path, e.data) for e in dup_copy.errors] == [
            (ErrorKind.exists, "/dup.txt", {"vfs.target": "/c2.txt"})
        ]

        # Mixed move batch where pair 1 creates /uncommitted.txt and pair 2 misses into it never leaks /uncommitted.txt.
        mixed = await storage.move(
            operations=[
                ResolvedPair(Path("/b2.txt"), Path("/uncommitted.txt")),
                ResolvedPair(Path("/missing.txt"), Path("/uncommitted.txt")),
            ],
            authority=SYSTEM,
        )
        assert [(e.kind, e.path, e.data) for e in mixed.errors] == [(ErrorKind.not_found, "/missing.txt", None)]


@pytest.mark.slow
async def test_ten_thousand_replayed_moves_probe_in_one_chunk_for_named_caller(tmp_path: pathlib.Path) -> None:
    """10,000 replayed moves by a named caller probe destinations in one chunked SELECT."""
    async with _storage(None, tmp_path) as storage:
        assert (await storage.mkdir(path=Path("/src"), authority=ALICE)).success
        entries = [_file(f"/dst/f{i:05d}.txt", f"v{i}") for i in range(10_000)]
        assert (await storage.write(entries=entries, parents=True, authority=ALICE)).success
        await storage._host.settle_statistics()
        pairs = [ResolvedPair(Path(f"/src/f{i:05d}.txt"), Path(f"/dst/f{i:05d}.txt")) for i in range(10_000)]
        stmts = recorded(storage)
        again = await storage.move(operations=pairs, authority=ALICE)
        assert again.success is False and len(again.errors) == 10_000
        probe_selects = [sql for sql in stmts if sql.lstrip().upper().startswith("SELECT") and "content_hash" in sql]
        assert len(probe_selects) == 1
        sample = again.errors[0]
        assert sample.kind == ErrorKind.not_found and sample.path == "/src/f00000.txt"
        assert sample.data is not None and sample.data["vfs.target"] == "/dst/f00000.txt"
        assert set(sample.data["dest"]) == {"kind", "version", "vid", "content_hash"}


async def test_move_miss_enrichment_isolates_dest_vid_misses_prior_dests_and_exists_targets(
    tmp_path: pathlib.Path,
) -> None:
    """Regression pins for post-snapshot move miss enrichment across mixed-pair batches."""
    async with _storage(None, tmp_path) as storage:
        assert (
            await storage.write(
                entries=[_file("/a.txt", "a"), _file("/live.txt", "live")],
                authority=SYSTEM,
            )
        ).success
        live_stat = (await storage.stat(path=Path("/live.txt"), authority=SYSTEM)).one()
        expected_dest = {
            "vfs.target": "/live.txt",
            "dest": {
                "kind": "file",
                "version": live_stat.version,
                "vid": live_stat.vid,
                "content_hash": live_stat.content_hash,
            },
        }

        # 1. Pair 2 destination concrete-vid miss at /b.txt must NOT be rewritten with Pair 1's /live.txt dest.
        mixed_vid = await storage.move(
            operations=[ResolvedPair(Path("/b.txt"), Path("/live.txt")), ResolvedPair(Path("/a.txt"), Path("/b.txt"))],
            replace=True,
            if_dest_vids={Path("/b.txt"): "0" * 20},
            authority=SYSTEM,
        )
        assert mixed_vid.success is False and len(mixed_vid.errors) == 2
        assert (mixed_vid.errors[0].kind, mixed_vid.errors[0].path, mixed_vid.errors[0].data) == (
            ErrorKind.not_found,
            "/b.txt",
            expected_dest,
        )
        assert (mixed_vid.errors[1].kind, mixed_vid.errors[1].path, mixed_vid.errors[1].data) == (
            ErrorKind.not_found,
            "/b.txt",
            None,
        )

        # 2. Later pair landing at /b.txt must NOT retroactively suppress Pair 1's earlier /b.txt -> /live.txt miss.
        later_dest = await storage.move(
            operations=[ResolvedPair(Path("/b.txt"), Path("/live.txt")), ResolvedPair(Path("/a.txt"), Path("/b.txt"))],
            authority=SYSTEM,
        )
        assert later_dest.success is False and len(later_dest.errors) == 1
        assert (later_dest.errors[0].kind, later_dest.errors[0].path, later_dest.errors[0].data) == (
            ErrorKind.not_found,
            "/b.txt",
            expected_dest,
        )

        # 3. Pair 2 exists("/a.txt", target="/live.txt") names /live.txt as a source, not a refused dest.
        sibling_exists = await storage.move(
            operations=[
                ResolvedPair(Path("/b.txt"), Path("/live.txt")),
                ResolvedPair(Path("/live.txt"), Path("/a.txt")),
            ],
            authority=SYSTEM,
        )
        assert sibling_exists.success is False and len(sibling_exists.errors) == 2
        assert (sibling_exists.errors[0].kind, sibling_exists.errors[0].path, sibling_exists.errors[0].data) == (
            ErrorKind.not_found,
            "/b.txt",
            expected_dest,
        )
        assert sibling_exists.errors[1].kind == ErrorKind.exists and sibling_exists.errors[1].path == "/a.txt"
