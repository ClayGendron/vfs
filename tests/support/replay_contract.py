"""The replay contract: a keyed call keeps its answer with its change, and a resend gets that answer back.

Mixed into each conformance subclass whose storage declares the ``replay`` trait, so the in-memory
storage, a SQLite file and Postgres on both drivers run it. A keyed call that commits keeps its whole
answer; the same call sent again by the same caller with the same key gets that answer back with one
``vfs.replayed`` record, issues one select and changes nothing. A refused call keeps nothing, a key
names one call, and a key belongs to the caller that sent it.

"The same answer" is :func:`same_answer`: equal field by field, a NaN equal to a NaN, ``-0.0`` told
from ``0.0``, and a ``str`` or ``int`` subclass in a free-form place compared as the plain value the
storage keeps it as.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any, TypeVar, cast

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select, update

from tests.support.database_helpers import begin_as_writer
from tests.support.legs import left_to_the_file
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Edge, Entry
from vfs.ops import KEYED_OPS, REPLAY, Op
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, Grants, Outcome, ResultError, Severity
from vfs.storage import DeleteCall, GrantCall, MkdirCall, MoveCall, ResolvedPair, WriteCall, keyed_call
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import replays as replays_module
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy import Table

    from tests.support.statements import Recorded
    from vfs.models import Change
    from vfs.results import Rows

A = TypeVar("A", bound=Outcome)
"""The answer a helper is handed and gives back as the type it came."""

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
KEY = "job-7/step-1"


class Level(StrEnum):
    """A grant level a caller passes as an enum member, where the storage echoes it."""

    READ = "read"


class Name(str):
    """A caller's own ``str`` subclass, where the storage echoes the value it was handed."""

    __slots__ = ()


# ---------------------------------------------------------------------------
# The same answer
# ---------------------------------------------------------------------------


def same_answer(first: object, second: object) -> bool:
    """Whether *second* is *first* given back, in the sense the replay contract promises.

    Models compare field by field and extra by extra; a float compares exactly, a NaN equal to a NaN and
    the sign of a zero kept; a ``str`` or ``int`` subclass compares equal to the plain value it is kept as.
    """
    if isinstance(first, BaseModel):
        if type(first) is not type(second):
            return False
        assert isinstance(second, BaseModel)
        fields = type(first).model_fields
        return all(same_answer(getattr(first, name), getattr(second, name)) for name in fields) and same_answer(
            first.model_extra or {}, second.model_extra or {}
        )
    if type(first) is float:
        if type(second) is not float:
            return False
        if math.isnan(first):
            return math.isnan(second)
        return first == second and math.copysign(1.0, first) == math.copysign(1.0, second)
    if isinstance(first, dict):
        if not isinstance(second, dict) or first.keys() != second.keys():
            return False
        other = cast("dict[Any, Any]", second)
        return all(same_answer(value, other[key]) for key, value in first.items())
    if isinstance(first, (list, tuple)):
        items = cast("list[Any]", second)
        if type(first) is not type(second) or len(first) != len(items):
            return False
        return all(same_answer(a, b) for a, b in zip(first, items, strict=True))
    if isinstance(first, bool) or first is None:
        return type(first) is type(second) and first == second
    if isinstance(first, str):
        return type(second) in (type(first), str) and second == first
    if isinstance(first, int):
        return type(second) in (type(first), int) and second == first
    return type(first) is type(second) and first == second


def replayed_apart(result: A) -> tuple[A, list[ResultError]]:
    """*result* without its ``vfs.replayed`` records, and those records."""
    marks = [error for error in result.errors if error.kind == ErrorKind.replayed]
    kept = [error for error in result.errors if error.kind != ErrorKind.replayed]
    return result.model_copy(update={"errors": kept}), marks


# ---------------------------------------------------------------------------
# Rows and statements
# ---------------------------------------------------------------------------


async def count_rows(storage: DatabaseStorage, table: Table) -> int:
    """The rows *table* holds now, read in a session of the storage's own."""
    async with storage._host.session_factory() as session:
        return int((await session.execute(select(func.count()).select_from(table))).scalar_one())


async def answer_rows(storage: DatabaseStorage) -> tuple[int, int]:
    """The kept answers' head rows and page rows."""
    tables = storage._host.tables
    return await count_rows(storage, tables.replays), await count_rows(storage, tables.replay_pages)


async def heads(storage: DatabaseStorage) -> list[dict[str, Any]]:
    """Every head row, its times read as UTC."""
    replays = storage._host.tables.replays
    async with storage._host.session_factory() as session:
        rows = (await session.execute(select(replays))).mappings().all()
    return [{**row, "created_at": utc(row["created_at"]), "expires_at": utc(row["expires_at"])} for row in rows]


def utc(moment: datetime) -> datetime:
    """*moment* as an aware UTC time: SQLite gives a stored time back naive."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


async def world_counts(storage: DatabaseStorage) -> tuple[int, int, int, int]:
    """Entries, versions, edges and grants: what a resend must leave as the first send left it."""
    tables = storage._host.tables
    return (
        await count_rows(storage, tables.entry),
        await count_rows(storage, tables.versions),
        await count_rows(storage, tables.edges),
        await count_rows(storage, tables.grants),
    )


def counted(statements: Recorded) -> list[str]:
    """The statements a call ran, transaction control and session settings left out."""
    return [sql for sql in statements.verbs() if sql.upper() != "SET"]


# ---------------------------------------------------------------------------
# The cases of the first test: a setup the system actor runs, then the keyed call
# ---------------------------------------------------------------------------


def _file(path: str, body: str) -> Entry:
    return Entry(path=Path(path), content=body)


async def _seed(storage: DatabaseStorage) -> None:
    """Two files, a directory, an edge and a grant every case may lean on."""
    assert (await storage.write(entries=[_file("/a.txt", "one\n"), _file("/b.txt", "two\n")])).success
    assert (await storage.mkdir(path=Path("/d"))).success
    edge = Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type="cites", weight=0.5)
    assert (await storage.mkedge(edges=[edge])).success
    assert (await storage.grant(path=Path("/d"), principal="dave", level="read")).success


async def _team(storage: DatabaseStorage) -> None:
    """A folder ``/team`` closed to everyone, where alice holds read_write: what each lookup case leans on."""
    assert (await storage.mkdir(path=Path("/team"))).success
    assert (await storage.set_posture(path=Path("/team"), posture="none")).success
    assert (await storage.grant(path=Path("/team"), principal="alice", level="read_write")).success


async def _trashed(storage: DatabaseStorage) -> None:
    assert (await storage.write(entries=[_file("/t.txt", "t\n")])).success
    assert (await storage.delete(path=Path("/t.txt"))).success


def _edge(**fields: Any) -> Edge:
    return Edge(source=Path("/a.txt"), target=Path("/b.txt"), **{"edge_type": "cites", **fields})


def _pair(src: str, dest: str) -> ResolvedPair:
    return ResolvedPair(Path(src), Path(dest))


CAROL = Authority.of(Principal(Name("carol")))


CASES: dict[str, tuple[Callable[[DatabaseStorage], Awaitable[None]] | None, Any]] = {
    "write": (None, lambda s, k: s.write(entries=[_file("/new.txt", "new\n")], request_key=k, authority=ALICE)),
    "edit": (
        None,
        lambda s, k: s.edit(path=Path("/a.txt"), edits=[EditOperation("one", "uno")], request_key=k, authority=ALICE),
    ),
    "mkdir": (None, lambda s, k: s.mkdir(path=Path("/e/f"), parents=True, request_key=k, authority=ALICE)),
    "delete": (None, lambda s, k: s.delete(path=Path("/a.txt"), request_key=k, authority=ALICE)),
    "restore": (_trashed, lambda s, k: s.restore(path=Path("/t.txt"), request_key=k, authority=ALICE)),
    "copy": (None, lambda s, k: s.copy(operations=[_pair("/a.txt", "/d/c.txt")], request_key=k, authority=ALICE)),
    "move": (None, lambda s, k: s.move(operations=[_pair("/a.txt", "/d/m.txt")], request_key=k, authority=ALICE)),
    "mkedge": (
        None,
        lambda s, k: s.mkedge(edges=[_edge(edge_type="refs", weight=2.0)], request_key=k, authority=ALICE),
    ),
    "rmedge": (None, lambda s, k: s.rmedge(edges=[_edge()], request_key=k, authority=ALICE)),
    "grant": (
        None,
        lambda s, k: s.grant(path=Path("/d"), principal="erin", level="read", request_key=k, authority=ALICE),
    ),
    "revoke": (None, lambda s, k: s.revoke(path=Path("/d"), principal="dave", request_key=k, authority=ALICE)),
    "append": (
        None,
        lambda s, k: s.write(entries=[_file("/a.txt", "tail\n")], append=True, request_key=k, authority=ALICE),
    ),
    "unchanged-write": (
        None,
        lambda s, k: s.write(entries=[_file("/a.txt", "one\n")], request_key=k, authority=ALICE),
    ),
    "rmedge-missing": (
        None,
        lambda s, k: s.rmedge(edges=[_edge(edge_type="never")], request_key=k, authority=ALICE),
    ),
    "revoke-missing": (
        None,
        lambda s, k: s.revoke(path=Path("/d"), principal="nobody", request_key=k, authority=ALICE),
    ),
    "grant-level-enum": (
        None,
        lambda s, k: s.grant(path=Path("/d"), principal="erin", level=Level.READ, request_key=k, authority=ALICE),
    ),
    "revoke-principal-subclass": (
        None,
        lambda s, k: s.revoke(path=Path("/d"), principal=Name("dave"), request_key=k, authority=ALICE),
    ),
    "revoke-missing-principal-subclass": (
        None,
        lambda s, k: s.revoke(path=Path("/d"), principal=Name("nobody"), request_key=k, authority=ALICE),
    ),
    "grant-by-subclass-sub": (
        None,
        lambda s, k: s.grant(path=Path("/d"), principal="erin", level="read", request_key=k, authority=CAROL),
    ),
}

# The echoed strings each case's answer must hold as an exact ``str``: in its grants, or in a warning's data.
_ECHOES = {"principal_id", "level", "granted_by"}


def _echoed(result: Outcome) -> list[object]:
    """Every echoed caller value in the grants *result* holds and in its errors' data."""
    values: list[object] = []
    for grant in (result.grants if isinstance(result, Grants) else None) or ():
        values += [getattr(grant, key) for key in _ECHOES if getattr(grant, key) is not None]
    for error in result.errors:
        values += [value for key, value in (error.data or {}).items() if key in _ECHOES]
    return values


class ReplayContract:
    """The answer a keyed call keeps, on every storage that declares ``replay: keyed``."""

    @pytest.mark.parametrize("case", list(CASES))
    async def test_a_resend_gets_the_first_answer_once_marked(self, storage: DatabaseStorage, case: str) -> None:
        """Breaks if a resend runs its body again, reads more than one statement, or comes back unequal.

        A hit that skipped the ``vfs.replayed`` record, or a codec that dropped a NaN, a datetime or a mask,
        fails here; so does an echoed caller ``str`` subclass kept as itself in the first answer.
        """
        setup, call = CASES[case]
        await _seed(storage)
        if setup is not None:
            await setup(storage)
        first = await call(storage, KEY)
        assert first.success is True, first.errors
        assert not [e for e in first.errors if e.kind == ErrorKind.replayed]
        assert all(type(value) is str for value in _echoed(first)), _echoed(first)
        after_first = await world_counts(storage)
        [head] = await heads(storage)
        for _ in range(2):
            statements = recorded(storage)
            again = await call(storage, KEY)
            assert counted(statements) == ["SELECT"], statements
            plain, [mark] = replayed_apart(again)
            assert same_answer(first, plain), (first, plain)
            assert (mark.severity, mark.retryable, mark.path) == (Severity.info, False, None)
            assert mark.data is not None
            first_at = datetime.fromisoformat(mark.data["first_at"])
            expires_at = datetime.fromisoformat(mark.data["expires_at"])
            assert (first_at, expires_at) == (head["created_at"], head["expires_at"])
            assert await world_counts(storage) == after_first
            assert all(type(value) is str for value in _echoed(plain))
        if case in {"grant", "grant-level-enum", "grant-by-subclass-sub"}:
            [row] = first.grants
            [kept] = plain.grants
            assert type(kept.granted_at) is datetime and kept.granted_at == row.granted_at

    async def test_a_changed_call_under_a_live_key_is_refused_and_reveals_nothing(
        self, storage: DatabaseStorage
    ) -> None:
        """Breaks if a key's fingerprint misses an argument, or the refusal names the path, the body or the key."""
        entry = _file("/a.txt", "alpha\n")
        assert (await storage.write(entries=[entry], request_key=KEY, authority=ALICE)).success
        before = await world_counts(storage)
        other = Entry(path=Path("/b.txt"), content="beta\n")
        changed: dict[str, Callable[[], Awaitable[Rows[Change]]]] = {
            "verb": lambda: storage.mkdir(path=Path("/a.txt"), request_key=KEY, authority=ALICE),
            "path": lambda: storage.write(entries=[_file("/z.txt", "alpha\n")], request_key=KEY, authority=ALICE),
            "body": lambda: storage.write(entries=[_file("/a.txt", "omega\n")], request_key=KEY, authority=ALICE),
            "mime": lambda: storage.write(
                entries=[Entry(path=Path("/a.txt"), content="alpha\n", mime_type="text/x-other")],
                request_key=KEY,
                authority=ALICE,
            ),
            "order": lambda: storage.write(entries=[other, entry], request_key=KEY, authority=ALICE),
            "if_vids": lambda: storage.write(
                entries=[entry], if_vids={Path("/a.txt"): "absent"}, request_key=KEY, authority=ALICE
            ),
            "append": lambda: storage.write(entries=[entry], append=True, request_key=KEY, authority=ALICE),
            "parents": lambda: storage.write(entries=[entry], parents=True, request_key=KEY, authority=ALICE),
        }
        for label, call in changed.items():
            statements = recorded(storage)
            refused = await call()
            [error] = refused.errors
            assert (error.kind, error.path, error.data) == (ErrorKind.invalid, None, None), label
            assert error.message.endswith("request_key was sent before with other arguments, and a key names one call")
            assert "/a.txt" not in error.message and KEY not in error.message, label
            assert entry.content_hash is None or entry.content_hash not in error.message
            assert counted(statements) == ["SELECT"], (label, statements)
            assert await world_counts(storage) == before, label
        stamped = Entry(path=Path("/a.txt"), content="alpha\n", created_at=datetime(2001, 1, 1, tzinfo=UTC))
        restamped = stamped.model_copy(update={"updated_at": datetime(2002, 2, 2, tzinfo=UTC)})
        hit = await storage.write(entries=[restamped], request_key=KEY, authority=ALICE)
        assert [e.kind for e in hit.errors] == [ErrorKind.replayed]

    async def test_a_key_belongs_to_its_owner(self, storage: DatabaseStorage) -> None:
        """Breaks if the request id leaves out the actor, a subject, a scope, or keys on how the proof arrived."""
        call: dict[str, Any] = {"entries": [_file("/a.txt", "alpha\n")], "request_key": KEY}
        assert (await storage.write(**call, authority=ALICE)).success
        others = {
            "bob": BOB,
            "alice-scoped": Authority.of(Principal("alice", scopes=frozenset({"read"}))),
            "alice-and-bob": Authority.on_behalf_of({Principal("alice"), Principal("bob")}, actor=Principal("alice")),
            "system": SYSTEM,
        }
        for label, who in others.items():
            theirs = await storage.write(**call, authority=who)
            assert not [e for e in theirs.errors if e.kind == ErrorKind.replayed], label
        again = await storage.write(**call, authority=Authority.of(Principal("alice"), source_identity="token-2"))
        assert [e.kind for e in again.errors] == [ErrorKind.replayed]
        assert (await storage.mkdir(path=Path("/team"))).success
        assert (await storage.set_posture(path=Path("/team"), posture="none")).success
        assert (await storage.grant(path=Path("/team"), principal="alice", level="read_write")).success
        team: dict[str, Any] = {"entries": [_file("/team/t.txt", "t\n")], "request_key": "team-key"}
        first = await storage.write(**team, authority=ALICE)
        assert first.success, first.errors
        assert (await storage.revoke(path=Path("/team"), principal="alice")).success
        kept = await storage.write(**team, authority=ALICE)
        plain, [_mark] = replayed_apart(kept)
        assert same_answer(first, plain)
        # She owns the file she made, so her lost right shows on a file beside it.
        keyless = await storage.write(entries=[_file("/team/u.txt", "u\n")], authority=ALICE)
        assert [e.kind for e in keyless.errors] == [ErrorKind.permission_denied]
        statements = recorded(storage)
        anonymous = await storage.write(**call, authority=Authority.anonymous())
        [error] = anonymous.errors
        assert error.kind == ErrorKind.invalid
        assert error.message.endswith("request_key needs a named caller: the anonymous caller is shared by everyone")
        assert counted(statements) == []

    async def test_a_refused_call_keeps_nothing_and_its_key_runs_again(self, storage: DatabaseStorage) -> None:
        """Breaks if a refusal keeps an answer, or keeps its claim, so the corrected call is refused or replayed."""
        assert (await storage.write(entries=[_file("/b.txt", "taken\n")])).success
        before = await world_counts(storage)
        pair = [_file("/a.txt", "a\n"), _file("/b.txt", "b\n")]
        refused = await storage.write(entries=pair, if_absent=True, request_key=KEY, authority=ALICE)
        assert [e.kind for e in refused.errors] == [ErrorKind.exists]
        assert await answer_rows(storage) == (0, 0)
        assert await world_counts(storage) == before
        corrected = await storage.write(entries=pair[:1], if_absent=True, request_key=KEY, authority=ALICE)
        assert corrected.success is True and not corrected.errors
        assert (await answer_rows(storage))[0] == 1
        third = await storage.write(entries=pair[:1], if_absent=True, request_key=KEY, authority=ALICE)
        assert [e.kind for e in third.errors] == [ErrorKind.replayed]

    async def test_an_expired_answer_is_a_miss_and_the_key_runs_again(self, storage: DatabaseStorage) -> None:
        """Breaks if a lookup treats an answer as live at its expiry, or a renewal keeps the old answer id."""
        assert (await storage.write(entries=[_file("/a.txt", "a\n")])).success
        append: dict[str, Any] = {
            "entries": [_file("/a.txt", "tail\n")],
            "append": True,
            "request_key": KEY,
            "authority": ALICE,
        }
        assert (await storage.write(**append)).success
        [head] = await heads(storage)
        pages = (await answer_rows(storage))[1]
        storage._replays._clock = lambda: head["expires_at"]
        again = await storage.write(**append)
        assert again.success is True and not [e for e in again.errors if e.kind == ErrorKind.replayed]
        assert (await storage.read(path=Path("/a.txt"))).one().content == "a\ntail\ntail\n"
        [renewed] = await heads(storage)
        assert renewed["answer_id"] != head["answer_id"]
        assert (await answer_rows(storage))[1] == pages + 1

    @left_to_the_file("the second storage is another database, and nothing is asserted of the first")
    async def test_a_storage_that_keeps_no_answers_refuses_a_key(self, storage: DatabaseStorage) -> None:
        """Breaks if ``replay_hours=0`` still declares the trait, or a direct keyed call of a verb runs a statement."""
        host = storage._host
        keeps_none = DatabaseStorage(
            url=host.engine.url,
            engine_arguments=host.engine_arguments,
            schema=host.tables.entry.schema,
            replay_hours=0,
        )
        try:
            assert (await keeps_none.first_touch()).success
            assert "replay" not in keeps_none.traits()
            for op in sorted(KEYED_OPS):
                statements = recorded(keeps_none)
                [error] = (await CASES[op][1](keeps_none, KEY)).errors
                assert (error.kind, error.path) == (ErrorKind.unsupported, None), op
                assert error.message.endswith(
                    "this storage keeps no answers, so a call to it cannot carry a request_key"
                )
                assert counted(statements) == [], op
            assert (await keeps_none.write(entries=[_file("/a.txt", "a\n")], authority=ALICE)).success
            fs = AsyncVirtualFileSystem(storage=keeps_none)
            routed = await fs.write(path="/a.txt", content="a\n", request_key=KEY, authority=ALICE)
            assert [e.kind for e in routed.errors] == [ErrorKind.unsupported]
            assert routed.errors[0].message.endswith("keeps no answers, so a call there cannot carry a request_key")
            await fs.close()
        finally:
            await keeps_none.close()

    @pytest.mark.slow
    async def test_a_keyed_batch_of_ten_thousand_keeps_its_whole_answer(self, storage: DatabaseStorage) -> None:
        """Breaks if a batch's answer is cut, held in one unbounded row, or a resend reads more than one select."""
        entries = [_file(f"/batch/d{i % 100:03}/f{i:05}.txt", f"body {i}\n") for i in range(10_000)]
        first = await storage.write(entries=entries, parents=True, request_key=KEY, authority=ALICE)
        assert first.success is True and len(first.rows) == 10_000
        pages = storage._host.tables.replay_pages
        async with storage._host.session_factory() as session:
            sizes = [len(row.payload) for row in (await session.execute(select(pages.c.payload))).all()]
        assert len(sizes) == math.ceil(sum(sizes) / replays_module.ANSWER_PAGE_BYTES)
        assert max(sizes) <= replays_module.ANSWER_PAGE_BYTES
        statements = recorded(storage)
        again = await storage.write(entries=entries, parents=True, request_key=KEY, authority=ALICE)
        assert counted(statements) == ["SELECT"]
        plain, [_mark] = replayed_apart(again)
        assert same_answer(first, plain)

    async def test_keyed_call_refuses_a_verb_that_is_not_keyed(self, storage: DatabaseStorage) -> None:
        """Breaks if a verb outside the keyed set can be written as a call, or refusing it runs SQL."""
        for non_keyed in ("chmod", "read"):
            statements = recorded(storage)
            with pytest.raises(ValueError, match=f"lookup_replay checks a keyed verb; {non_keyed} is not one"):
                keyed_call(non_keyed, {})
            assert counted(statements) == []

    def test_a_keyed_call_refuses_an_unknown_field_and_a_missing_one(self) -> None:
        """Breaks if a call class accepts a keyword its verb does not take, or lacks one it requires."""
        with pytest.raises(TypeError):
            WriteCall(entries=[], **cast("Any", {"unknown_arg": 1}))
        with pytest.raises(TypeError):
            MkdirCall(**cast("Any", {}))

    @pytest.mark.parametrize(
        "call",
        [
            WriteCall(entries=[Entry(path=Path("/team/empty.bin"), source="bytes")]),
            WriteCall(entries=[_file("/team/a.txt", "a\n"), _file("/team/b.txt", "b\n")], append=True),
            WriteCall(entries=[_file("/team/a.txt", "a\n")], if_vids={Path("/team/a.txt"): "absent"}, append=True),
        ],
        ids=["bodiless", "append-of-two", "append-over-absent"],
    )
    async def test_lookup_replay_misses_a_write_its_prelude_refuses_without_sql(
        self, storage: DatabaseStorage, call: WriteCall
    ) -> None:
        """Breaks if a write the verb refuses before any read is looked up in the replay table."""
        await _team(storage)
        statements = recorded(storage)
        assert await storage.lookup_replay(call, request_key="k-prelude", authority=ALICE) is None
        assert counted(statements) == []

    async def test_lookup_replay_refuses_an_anonymous_caller_without_sql(self, storage: DatabaseStorage) -> None:
        """Breaks if an anonymous caller's key is looked up, or refused with anything but ``invalid``."""
        await _team(storage)
        statements = recorded(storage)
        refused = await storage.lookup_replay(
            WriteCall(entries=[_file("/team/w.txt", "hi\n")]), request_key="k-anon", authority=Authority.anonymous()
        )
        assert refused is not None and [e.kind for e in refused.errors] == [ErrorKind.invalid]
        assert counted(statements) == []

    async def test_lookup_replay_misses_an_unused_key_in_one_select(self, storage: DatabaseStorage) -> None:
        """Breaks if a key no call has used is found, or the lookup runs more than one statement."""
        await _team(storage)
        statements = recorded(storage)
        call = WriteCall(entries=[_file("/team/w.txt", "hello\n")])
        assert await storage.lookup_replay(call, request_key="k-write", authority=ALICE) is None
        assert counted(statements) == ["SELECT"]

    async def test_lookup_replay_hits_a_keyed_write_with_its_defaults_written_out(
        self, storage: DatabaseStorage
    ) -> None:
        """Breaks if a call with its defaults written out misses the answer the verb stored with them omitted."""
        await _team(storage)
        entries = [_file("/team/w.txt", "hello\n")]
        first = await storage.write(entries=entries, request_key="k-write", authority=ALICE)
        assert first.success
        explicit = WriteCall(entries=entries, if_vids=None, if_absent=False, append=False, parents=False)
        statements = recorded(storage)
        hit = await storage.lookup_replay(explicit, request_key="k-write", authority=ALICE)
        assert counted(statements) == ["SELECT"]
        assert hit is not None
        plain, [_mark] = replayed_apart(hit)
        assert same_answer(first, plain)

    async def test_lookup_replay_hits_a_keyed_write_after_the_right_is_revoked(self, storage: DatabaseStorage) -> None:
        """Breaks if a hit checks the caller's rights again: the stored answer stands after a revoke."""
        await _team(storage)
        entries = [_file("/team/w.txt", "hello\n")]
        first = await storage.write(entries=entries, request_key="k-write", authority=ALICE)
        assert (await storage.revoke(path=Path("/team"), principal="alice")).success
        statements = recorded(storage)
        hit = await storage.lookup_replay(WriteCall(entries=entries), request_key="k-write", authority=ALICE)
        assert counted(statements) == ["SELECT"]
        assert hit is not None
        plain, [_mark] = replayed_apart(hit)
        assert same_answer(first, plain)

    async def test_lookup_replay_refuses_a_changed_body_under_a_used_key(self, storage: DatabaseStorage) -> None:
        """Breaks if a key sent again with another body is answered with the stored answer."""
        await _team(storage)
        assert (
            await storage.write(entries=[_file("/team/w.txt", "hello\n")], request_key="k-write", authority=ALICE)
        ).success
        statements = recorded(storage)
        mismatch = await storage.lookup_replay(
            WriteCall(entries=[_file("/team/w.txt", "changed\n")]), request_key="k-write", authority=ALICE
        )
        assert counted(statements) == ["SELECT"]
        assert mismatch is not None and [e.kind for e in mismatch.errors] == [ErrorKind.invalid]

    async def test_lookup_replay_misses_another_callers_key(self, storage: DatabaseStorage) -> None:
        """Breaks if one caller's request key finds another caller's stored answer."""
        await _team(storage)
        entries = [_file("/team/w.txt", "hello\n")]
        assert (await storage.write(entries=entries, request_key="k-write", authority=ALICE)).success
        assert await storage.lookup_replay(WriteCall(entries=entries), request_key="k-write", authority=BOB) is None

    async def test_lookup_replay_hits_a_keyed_move_after_the_right_is_revoked(self, storage: DatabaseStorage) -> None:
        """Breaks if a keyed move is found before it runs, or missed once it ran and the right was revoked."""
        await _team(storage)
        assert (await storage.write(entries=[_file("/team/src.txt", "move me\n")], authority=ALICE)).success
        move_ops = [ResolvedPair(Path("/team/src.txt"), Path("/team/dst.txt"))]
        move_call = MoveCall(operations=move_ops)
        statements = recorded(storage)
        assert await storage.lookup_replay(move_call, request_key="k-move", authority=ALICE) is None
        assert counted(statements) == ["SELECT"]
        first = await storage.move(operations=move_ops, request_key="k-move", authority=ALICE)
        assert first.success
        assert (await storage.revoke(path=Path("/team"), principal="alice")).success
        statements = recorded(storage)
        hit = await storage.lookup_replay(move_call, request_key="k-move", authority=ALICE)
        assert counted(statements) == ["SELECT"]
        assert hit is not None
        plain, [_mark] = replayed_apart(hit)
        assert same_answer(first, plain)

    async def test_lookup_replay_hits_a_keyed_delete_with_its_defaults_written_out(
        self, storage: DatabaseStorage
    ) -> None:
        """Breaks if ``cascade=True, if_vids=None`` written out misses the delete stored with them omitted."""
        await _team(storage)
        assert (await storage.write(entries=[_file("/team/dst.txt", "gone\n")], authority=ALICE)).success
        first = await storage.delete(path=Path("/team/dst.txt"), request_key="k-del", authority=ALICE)
        assert first.success
        hit = await storage.lookup_replay(
            DeleteCall(path=Path("/team/dst.txt"), cascade=True, if_vids=None), request_key="k-del", authority=ALICE
        )
        assert hit is not None
        plain, [_mark] = replayed_apart(hit)
        assert same_answer(first, plain)

    async def test_lookup_replay_hits_a_keyed_grant_given_as_string_subclasses(self, storage: DatabaseStorage) -> None:
        """Breaks if a grant whose principal and level are ``str`` subclasses is digested apart from plain ones."""
        await _team(storage)
        read_level: Any = Level.READ
        grant_call = GrantCall(path=Path("/team"), principal=Name("bob"), level=read_level)
        statements = recorded(storage)
        assert await storage.lookup_replay(grant_call, request_key="k-grant", authority=ALICE) is None
        assert counted(statements) == ["SELECT"]
        first = await storage.grant(
            path=Path("/team"), principal=Name("bob"), level=read_level, request_key="k-grant", authority=ALICE
        )
        assert first.success
        assert (await storage.revoke(path=Path("/team"), principal="alice")).success
        statements = recorded(storage)
        hit = await storage.lookup_replay(grant_call, request_key="k-grant", authority=ALICE)
        assert counted(statements) == ["SELECT"]
        assert hit is not None
        plain, [_mark] = replayed_apart(hit)
        assert same_answer(first, plain)
        assert await storage.lookup_replay(grant_call, request_key="k-grant", authority=BOB) is None

    def test_every_replay_form_has_a_conformance_driver(self) -> None:
        """Breaks if a form is added to ``REPLAY`` without a conformance driver here."""
        expected = {(op, answer.form) for op, row in REPLAY.items() for answer in row.answers}
        assert set(KEYLESS_DRIVERS) == expected

    @pytest.mark.parametrize(
        ("op", "form"),
        [(op, answer.form) for op, row in REPLAY.items() for answer in row.answers],
        ids=[f"{op}-{answer.form}" for op, row in REPLAY.items() for answer in row.answers],
    )
    async def test_each_form_sent_twice_answers_as_its_row_says(
        self, storage: DatabaseStorage, op: Op, form: str
    ) -> None:
        """Every ``(op, form)`` in ``REPLAY`` sent twice without a key matches its declared answer and state."""
        answer = next(item for item in REPLAY[op].answers if item.form == form)
        await _seed(storage)
        call = await KEYLESS_DRIVERS[(op, form)](storage)
        first = await call()
        assert first.success is True, (op, form, first.errors)
        after_first = await _keyless_state(storage)

        second = await call()
        if answer.severity == "error":
            assert second.success is False, (op, form, second)
            assert not getattr(second, "rows", ()), (op, form, second)
            [error] = second.errors
            assert (error.kind, error.severity) == (answer.kind, Severity.error), (op, form, error)
            assert set((error.data or {}).keys()) == answer.data, (op, form, error.data)
            if "dest" in answer.data:
                assert error.data is not None and isinstance(error.data["dest"], dict)
                assert set(error.data["dest"]) == {"kind", "version", "vid", "content_hash"}
                assert "entry_id" not in error.data["dest"]
            assert "entry_id" not in (error.data or {})
        else:
            assert second.success is True, (op, form, second.errors)
            if answer.status is not None:
                rows = getattr(second, "rows", ())
                assert len(rows) == 1 and rows[0].status == answer.status, (op, form, rows)
            else:
                assert not getattr(second, "rows", ()), (op, form, second)
            if answer.kind is not None:
                [note] = second.errors
                assert (note.kind, note.severity) == (answer.kind, Severity(answer.severity)), (op, form, note)
                assert set((note.data or {}).keys()) == answer.data, (op, form, note.data)
            else:
                assert second.errors == [], (op, form, second.errors)

        after_second = await _keyless_state(storage)
        if answer.applies_twice:
            assert after_second != after_first, (op, form)
        else:
            assert after_second == after_first, (op, form, after_first, after_second)


# ---------------------------------------------------------------------------
# Keyless replay drivers — one per (op, form) in REPLAY
# ---------------------------------------------------------------------------


async def _keyless_state(storage: DatabaseStorage) -> tuple[Any, ...]:
    """Observable namespace, version, edge, grant and membership counts plus live /a.txt body."""
    tables = storage._host.tables
    counts = await world_counts(storage)
    members = await count_rows(storage, tables.memberships)
    read_a = await storage.read(path=Path("/a.txt"), authority=SYSTEM)
    a_body = read_a.rows[0].content if read_a.success and read_a.rows else None
    a_ver = read_a.rows[0].version if read_a.success and read_a.rows else None
    return (*counts, members, a_body, a_ver)


async def _vid_of(storage: DatabaseStorage, path: str) -> str:
    row = (await storage.stat(path=Path(path), authority=SYSTEM)).one()
    assert row.vid is not None
    return row.vid


async def _prepare_write_if_vid(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    vid = await _vid_of(storage, "/a.txt")
    return lambda: storage.write(entries=[_file("/a.txt", "same-v2\n")], if_vids={Path("/a.txt"): vid}, authority=ALICE)


async def _prepare_edit_if_vid(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    vid = await _vid_of(storage, "/a.txt")
    return lambda: storage.edit(
        path=Path("/a.txt"), edits=[EditOperation("one", "uno")], if_vids={Path("/a.txt"): vid}, authority=ALICE
    )


async def _prepare_delete_if_vid(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    vid = await _vid_of(storage, "/a.txt")
    return lambda: storage.delete(path=Path("/a.txt"), if_vids={Path("/a.txt"): vid}, authority=ALICE)


async def _prepare_restore(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    await _trashed(storage)
    return lambda: storage.restore(path=Path("/t.txt"), authority=ALICE)


async def _prepare_destroy_trash_view(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    await _trashed(storage)
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        stored_days = int(
            (await session.execute(select(tables.meta.c.trash_days).where(tables.meta.c.id == 1))).scalar_one()
        )
        old_time = datetime.now(UTC) - timedelta(days=stored_days + 2)
        await session.execute(update(tables.entry).where(tables.entry.c.path == "/t.txt").values(deleted_at=old_time))
        await session.commit()
    return lambda: storage.destroy(path=Path(TRASH_ROOT), authority=SYSTEM)


async def _prepare_destroy_path(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    await _trashed(storage)
    return lambda: storage.destroy(path=Path(f"{TRASH_ROOT}/t.txt"), authority=SYSTEM)


async def _prepare_accept_body(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        eid = (
            await session.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/a.txt"))
        ).scalar_one()
    async with storage._host.session_factory() as session, session.begin():
        await session.execute(
            update(tables.content).where(tables.content.c.entry_id == eid).values(content="corrupt\n")
        )
    return lambda: storage.accept_body(path=Path("/a.txt"), authority=SYSTEM)


async def _prepare_remove_member(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
    assert (await storage.add_member(group="group:team", member="erin", authority=SYSTEM)).success
    return lambda: storage.remove_member(group="group:team", member="erin", authority=SYSTEM)


def _direct(
    fn: Callable[[DatabaseStorage], Awaitable[Outcome]],
) -> Callable[[DatabaseStorage], Awaitable[Callable[[], Awaitable[Outcome]]]]:
    async def _prep(storage: DatabaseStorage) -> Callable[[], Awaitable[Outcome]]:
        return lambda: fn(storage)

    return _prep


KEYLESS_DRIVERS: dict[tuple[Op, str], Callable[[DatabaseStorage], Awaitable[Callable[[], Awaitable[Outcome]]]]] = {
    ("write", "plain"): _direct(lambda s: s.write(entries=[_file("/w.txt", "body\n")], authority=ALICE)),
    ("write", "if_vid"): _prepare_write_if_vid,
    ("write", "if_absent"): _direct(
        lambda s: s.write(entries=[_file("/w.txt", "body\n")], if_absent=True, authority=ALICE)
    ),
    ("write", "append"): _direct(lambda s: s.write(entries=[_file("/a.txt", "tail\n")], append=True, authority=ALICE)),
    ("edit", "old_gone"): _direct(
        lambda s: s.edit(path=Path("/a.txt"), edits=[EditOperation("one", "uno")], authority=ALICE)
    ),
    ("edit", "new_holds_old"): _direct(
        lambda s: s.edit(path=Path("/a.txt"), edits=[EditOperation("one", "one+")], authority=ALICE)
    ),
    ("edit", "if_vid"): _prepare_edit_if_vid,
    ("mkdir", "plain"): _direct(lambda s: s.mkdir(path=Path("/newdir"), authority=ALICE)),
    ("mkdir", "exist_ok"): _direct(lambda s: s.mkdir(path=Path("/newdir"), exist_ok=True, authority=ALICE)),
    ("delete", "plain"): _direct(lambda s: s.delete(path=Path("/a.txt"), authority=ALICE)),
    ("delete", "if_vid"): _prepare_delete_if_vid,
    ("restore", "plain"): _prepare_restore,
    ("destroy", "trash_view"): _prepare_destroy_trash_view,
    ("destroy", "path"): _prepare_destroy_path,
    ("accept_body", "plain"): _prepare_accept_body,
    ("chmod", "plain"): _direct(lambda s: s.chmod(path=Path("/a.txt"), executable=True, authority=ALICE)),
    ("copy", "plain"): _direct(lambda s: s.copy(operations=[_pair("/a.txt", "/d/c.txt")], authority=ALICE)),
    ("copy", "replace"): _direct(
        lambda s: s.copy(operations=[_pair("/a.txt", "/b.txt")], replace=True, authority=ALICE)
    ),
    ("move", "plain"): _direct(lambda s: s.move(operations=[_pair("/a.txt", "/d/m.txt")], authority=ALICE)),
    ("move", "replace"): _direct(
        lambda s: s.move(operations=[_pair("/a.txt", "/b.txt")], replace=True, authority=ALICE)
    ),
    ("mkedge", "plain"): _direct(lambda s: s.mkedge(edges=[_edge(edge_type="refs", weight=1.0)], authority=ALICE)),
    ("rmedge", "plain"): _direct(lambda s: s.rmedge(edges=[_edge()], authority=ALICE)),
    ("grant", "plain"): _direct(lambda s: s.grant(path=Path("/d"), principal="erin", level="read", authority=ALICE)),
    ("revoke", "plain"): _direct(lambda s: s.revoke(path=Path("/d"), principal="dave", authority=ALICE)),
    ("set_posture", "plain"): _direct(lambda s: s.set_posture(path=Path("/d"), posture="read", authority=SYSTEM)),
    ("add_member", "plain"): _direct(lambda s: s.add_member(group="group:team", member="erin", authority=SYSTEM)),
    ("remove_member", "plain"): _prepare_remove_member,
}
