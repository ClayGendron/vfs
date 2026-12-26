"""A session handle: made by one awaited call, holding its people and its name, and never opened or closed."""

from __future__ import annotations

import copy
import inspect
import pickle
from typing import TYPE_CHECKING, Any

import pytest

from tests.base.test_authority import ALICE, CALLS
from tests.support.base_doubles import RecorderStorage
from tests.support.kernel_store import Gate, besides_filing, filing_reads, statements_of
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import ValidationError
from vfs.kernel_store.store import KernelStore
from vfs.ops import ALL_OPS, MUTATING_OPS, Op
from vfs.results import ErrorKind
from vfs.session import AsyncSession
from vfs.session_guard import SessionGuard
from vfs.session_ids import check_session_id
from vfs.session_records import SessionRef
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import Session, VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import Iterator

ANN = Authority.of(Principal("ann"))
REF = SessionRef("alice", "c", None, ("alice",), "alice")


@pytest.fixture
def sync_fs() -> Iterator[VirtualFileSystem]:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        yield fs


def _one_invalid(refused: pytest.ExceptionInfo[ValidationError]) -> None:
    assert refused.value.result is not None
    [error] = refused.value.result.errors
    assert error.kind is ErrorKind.invalid


# ---------------------------------------------------------------------------
# Asking for a handle
# ---------------------------------------------------------------------------


async def test_asking_twice_for_one_session_gives_two_handles_to_it() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    handles = [await fs.session("c", authority=ALICE), await fs.session("c", authority=ALICE)]
    assert len({id(handle) for handle in handles}) == 2
    assert [(handle.owner_id, handle.id) for handle in handles] == [("alice", "c"), ("alice", "c")]
    assert (await fs.sessions(authority=Authority.system())).rows[0].id == "c"
    await fs.close()


async def test_a_session_with_no_id_is_given_one() -> None:
    made = (await AsyncVirtualFileSystem(storage=RecorderStorage()).session(authority=ALICE)).id
    assert check_session_id(made) == made and made.startswith("ses_")


async def test_an_anonymous_authority_owns_no_session() -> None:
    """Mutant: drop the anonymous check, and every anonymous caller is one owner of every id."""
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    anonymous_default = AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=Authority.anonymous())
    for ask in (
        lambda: fs.session("c", authority=Authority.anonymous()),
        lambda: fs.session(),
        lambda: anonymous_default.session(),
    ):
        with pytest.raises(ValidationError, match="an anonymous caller owns no session") as refused:
            await ask()
        _one_invalid(refused)
    defaulted = AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=ALICE)
    assert (await defaulted.session()).authority is ALICE
    with pytest.raises(ValidationError, match="an anonymous caller owns no session") as built:
        AsyncSession(fs, Authority.anonymous(), REF)
    _one_invalid(built)


def test_the_sync_face_refuses_what_the_async_face_refuses(sync_fs: VirtualFileSystem) -> None:
    for ask in (lambda: sync_fs.session("c", authority=Authority.anonymous()), lambda: sync_fs.session()):
        with pytest.raises(ValidationError, match="an anonymous caller owns no session") as refused:
            ask()
        _one_invalid(refused)
    with pytest.raises(ValidationError, match=r"\.vfs") as reserved:
        sync_fs.session(".vfs", authority=ALICE)
    _one_invalid(reserved)
    with pytest.raises(TypeError, match="ref must be a SessionRef"):
        Session(sync_fs, ALICE, "c")  # ty: ignore[invalid-argument-type]


async def test_the_system_authority_owns_a_session() -> None:
    handle = await AsyncVirtualFileSystem(storage=RecorderStorage()).session("c", authority=Authority.system())
    assert handle.authority.is_system
    assert (handle.owner_id, handle.audience.id, handle.audience.members) == ("system", "system", ())


async def test_a_wrong_type_is_refused() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    with pytest.raises(TypeError, match="authority must be an Authority, got str"):
        await fs.session("c", authority="alice")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="a session id is a str, got int"):
        await fs.session(7, authority=ALICE)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="authority must be an Authority, got str"):
        AsyncSession(fs, "alice", REF)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match=r"ref must be a SessionRef, got str; a handle is made by fs.session"):
        AsyncSession(fs, ALICE, "c")  # ty: ignore[invalid-argument-type]


async def test_an_unlawful_id_is_refused_by_the_call() -> None:
    with pytest.raises(ValidationError) as slashed:
        await AsyncVirtualFileSystem(storage=RecorderStorage()).session("a/b", authority=ALICE)
    _one_invalid(slashed)


# ---------------------------------------------------------------------------
# What a handle holds
# ---------------------------------------------------------------------------


def test_a_handle_offers_no_way_to_change_itself(sync_fs: VirtualFileSystem) -> None:
    handles: list[Any] = [AsyncSession(sync_fs._fs, ALICE, REF), sync_fs.session("c", authority=ALICE)]
    for handle in handles:
        for name in ("authority", "id", "owner_id", "audience"):
            with pytest.raises(AttributeError):
                setattr(handle, name, ANN)
    assert [handle.authority for handle in handles] == [ALICE, ALICE.in_session("/tmp/alice/c")]
    assert [handle.owner_id for handle in handles] == ["alice", "alice"]


def test_a_handle_is_never_pickled(sync_fs: VirtualFileSystem) -> None:
    """Mutant: drop ``__reduce__``, and a copy or a pickle carries the kernel, or fails by accident."""
    handles = [AsyncSession(sync_fs._fs, ALICE, REF), sync_fs.session("c", authority=ALICE)]
    for handle in handles:
        with pytest.raises(TypeError, match="cannot be pickled; pass its people and its id"):
            pickle.dumps(handle)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.copy(handle)


async def test_a_right_taken_away_binds_the_next_call_through_a_handle() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=Authority.system())
    assert (await fs.write(path="/d/f.txt", content="x", parents=True)).success is True
    assert (await fs.set_posture("/", "none")).success is True
    assert (await fs.grant("/d", "ann", "read")).success is True
    handle = await fs.session("c", authority=ANN)
    assert (await handle.read("/d/f.txt")).success is True
    assert (await fs.revoke("/d", "ann")).success is True
    refused = await handle.read("/d/f.txt")
    assert refused.success is False
    await fs.close()


async def test_delete_on_a_handle_is_the_file_verb() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    handle = await fs.session("c", authority=ALICE)
    expected = await fs.delete(authority=ALICE)
    assert expected.errors[0].kind is ErrorKind.invalid
    assert await handle.delete() == expected
    assert await handle.delete(path=None) == expected


async def test_a_verb_through_a_handle_writes_nothing_to_the_store_and_only_a_change_reads_it() -> None:
    """Mutant: touch the session from a verb, and every read of every agent writes a row of the store."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
    handle = await fs.session("c", authority=ALICE)
    sent = statements_of(fs._kernel_store)
    verbs = [name for name in sorted(ALL_OPS) if inspect.iscoroutinefunction(getattr(AsyncSession, name))]
    assert verbs == sorted(ALL_OPS)
    looked: dict[str, list[str]] = {}
    filed: dict[str, int] = {}
    gate = Gate()
    # The flush is held, so what a verb leaves behind waits and every statement is the verb's own.
    with seams.installed("kernel-store:before-flush", gate):
        # A destroy of the root's trash runs the pass over sessions, which is the store's own work.
        for op in verbs:
            if op != "destroy":
                before = len(sent)
                await getattr(handle, op)(**CALLS[op])
                looked[op] = [item.sql.split()[0] for item in besides_filing(sent[before:])]
                filed[op] = len(filing_reads(sent[before:]))
        assert handle.audience.members == ("alice",)
        gate.open()
    # A change that may be held reads the key and the stamps; the write finds the read's stamp waiting.
    lookup = ["SELECT", "SELECT"]
    assert {op: words for op, words in looked.items() if words} == {"delete": lookup, "edit": lookup, "move": lookup}
    # A change that reaches a storage reads its session's life twice: before the call, and as the confirm.
    reached = MUTATING_OPS - {"destroy", "accept_body"}
    assert {op: reads for op, reads in filed.items() if reads} == dict.fromkeys(reached, 2)
    await fs.close()


@pytest.mark.parametrize("face", [AsyncSession, Session])
def test_a_session_cannot_reach_the_guard_or_the_store(face: type) -> None:
    """Guards a public member of a handle, or of its guard, that is or returns the store or the guard itself."""
    for owner in (face, SessionGuard):
        public = sorted(name for name in dir(owner) if not name.startswith("_"))
        assert public, owner
        for name in public:
            member = inspect.getattr_static(owner, name)
            assert not isinstance(member, (KernelStore, SessionGuard)), name
            returns = inspect.signature(member.fget if isinstance(member, property) else member).return_annotation
            assert "KernelStore" not in str(returns) and "SessionGuard" not in str(returns), name
    assert not {"store", "guard", "meter"} & set(dir(face))
    assert set(SessionGuard.__slots__) == {"_fs", "_meter", "_ref", "_store", "_turn", "_write_guard"}
    assert set(AsyncSession.__slots__) == {"_authority", "_fs", "_id", "_ref", "_turn", "_write_guard"}


@pytest.mark.parametrize("op", sorted(ALL_OPS))
async def test_a_handle_on_a_closed_file_system_answers_as_the_file_system(op: Op) -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    handle = await fs.session("c", authority=ALICE)
    await fs.close()
    result = await getattr(handle, op)(**CALLS[op])
    assert result.success is False and result.op == op
    assert result.errors[0].kind is ErrorKind.backend_unavailable
    assert storage.calls == []


async def test_a_call_for_a_session_on_a_closed_file_system_raises_the_stores_error() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.close()
    with pytest.raises(Exception, match="closed") as refused:
        await fs.session("c", authority=ALICE)
    assert type(refused.value).__name__ == "VFSError"
