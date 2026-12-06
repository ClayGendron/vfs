"""A session handle: asked for by authority and id, made with no I/O, and never opened or closed."""

from __future__ import annotations

import copy
import pickle
from typing import TYPE_CHECKING, Any

import pytest

from tests.base.test_authority import ALICE, CALLS
from tests.support.base_doubles import RecorderStorage
from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import ValidationError
from vfs.ops import ALL_OPS, Op
from vfs.results import ErrorKind
from vfs.session import AsyncSession
from vfs.session_ids import check_session_id
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.sync import Session, VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path as FsPath

ANN = Authority.of(Principal("ann"))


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


async def test_asking_for_a_session_issues_no_statement(tmp_path: FsPath) -> None:
    storage = SQLiteStorage(path=str(tmp_path / "data.db"))
    fs = AsyncVirtualFileSystem(storage=storage)
    statements = recorded(storage)
    handles = [fs.session(ALICE, "c"), fs.session(ALICE, "c"), fs.session(ALICE)]
    assert statements.verbs() == []
    assert len({id(handle) for handle in handles}) == 3
    assert [handle.id for handle in handles[:2]] == ["c", "c"]
    await fs.close()


def test_a_session_with_no_id_is_given_one() -> None:
    made = AsyncVirtualFileSystem(storage=RecorderStorage()).session(ALICE).id
    assert check_session_id(made) == made and made.startswith("ses_")


def test_an_anonymous_authority_owns_no_session(sync_fs: VirtualFileSystem) -> None:
    """Mutant: drop the anonymous check, and every anonymous caller is one owner of every id."""
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    anonymous_default = AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=Authority.anonymous())
    for ask in (
        lambda: fs.session(Authority.anonymous(), "c"),
        lambda: fs.session(),
        lambda: anonymous_default.session(),
        lambda: AsyncSession(fs, Authority.anonymous(), "c"),
        lambda: sync_fs.session(Authority.anonymous(), "c"),
        lambda: sync_fs.session(),
        lambda: Session(sync_fs, Authority.anonymous(), "c"),
    ):
        with pytest.raises(ValidationError, match="an anonymous caller owns no session") as refused:
            ask()
        _one_invalid(refused)
    defaulted = AsyncVirtualFileSystem(storage=RecorderStorage(), default_authority=ALICE)
    assert defaulted.session().authority is ALICE


def test_the_system_authority_owns_a_session() -> None:
    assert AsyncVirtualFileSystem(storage=RecorderStorage()).session(Authority.system(), "c").authority.is_system


def test_a_wrong_type_is_refused() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    with pytest.raises(TypeError, match="authority must be an Authority, got str"):
        fs.session("alice")  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="a session id is a str, got int"):
        fs.session(ALICE, 7)  # ty: ignore[invalid-argument-type]


def test_an_unlawful_id_is_refused_by_the_handle(sync_fs: VirtualFileSystem) -> None:
    with pytest.raises(ValidationError) as slashed:
        AsyncVirtualFileSystem(storage=RecorderStorage()).session(ALICE, "a/b")
    _one_invalid(slashed)
    with pytest.raises(ValidationError, match=r"\.vfs") as reserved:
        Session(sync_fs, ALICE, ".vfs")
    _one_invalid(reserved)


# ---------------------------------------------------------------------------
# What a handle holds
# ---------------------------------------------------------------------------


def test_a_handle_offers_no_way_to_change_itself(sync_fs: VirtualFileSystem) -> None:
    handles: list[Any] = [AsyncVirtualFileSystem(storage=RecorderStorage()).session(ALICE, "c"), sync_fs.session(ALICE)]
    for handle in handles:
        with pytest.raises(AttributeError):
            handle.authority = ANN
        with pytest.raises(AttributeError):
            handle.id = "other"
    assert [handle.authority for handle in handles] == [ALICE, ALICE]


def test_a_handle_is_never_pickled(sync_fs: VirtualFileSystem) -> None:
    """Mutant: drop ``__reduce__``, and a copy or a pickle carries the kernel, or fails by accident."""
    handles = [AsyncVirtualFileSystem(storage=RecorderStorage()).session(ALICE, "c"), sync_fs.session(ALICE, "c")]
    for handle in handles:
        with pytest.raises(TypeError, match="cannot be pickled; pass its authority and its id"):
            pickle.dumps(handle)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.copy(handle)


async def test_a_right_taken_away_binds_the_next_call_through_a_handle() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=Authority.system())
    assert (await fs.write(path="/d/f.txt", content="x", parents=True)).success is True
    assert (await fs.set_posture("/", "none")).success is True
    assert (await fs.grant("/d", "ann", "read")).success is True
    handle = fs.session(ANN, "c")
    assert (await handle.read("/d/f.txt")).success is True
    assert (await fs.revoke("/d", "ann")).success is True
    refused = await handle.read("/d/f.txt")
    assert refused.success is False
    await fs.close()


async def test_delete_on_a_handle_is_the_file_verb() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage())
    handle = fs.session(ALICE, "c")
    expected = await fs.delete(authority=ALICE)
    assert expected.errors[0].kind is ErrorKind.invalid
    assert await handle.delete() == expected
    assert await handle.delete(path=None) == expected


@pytest.mark.parametrize("op", sorted(ALL_OPS))
async def test_a_handle_on_a_closed_file_system_answers_as_the_file_system(op: Op) -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.close()
    handle = fs.session(ALICE, "c")
    result = await getattr(handle, op)(**CALLS[op])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.backend_unavailable
    assert storage.calls == []
