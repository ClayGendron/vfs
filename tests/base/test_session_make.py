"""``fs.session``: one awaited call that finds a session for a principal or an audience, or makes it."""

from __future__ import annotations

from typing import Any

import pytest

from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import ValidationError, VFSError
from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.results import ErrorKind, classified
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()


@pytest.fixture
async def fs() -> Any:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYSTEM)
    yield kernel
    await kernel.close()


def _invalid(refused: pytest.ExceptionInfo[VFSError]) -> None:
    assert refused.value.result is not None
    [error] = refused.value.result.errors
    assert error.kind is ErrorKind.invalid


# ---------------------------------------------------------------------------
# Who a session is for
# ---------------------------------------------------------------------------


async def test_a_principal_and_an_audience_of_that_one_principal_are_one_session(fs: AsyncVirtualFileSystem) -> None:
    by_principal = await fs.session("thread-7", principal="ann", actor="assistant")
    by_audience = await fs.session("thread-7", audience=["ann"])
    by_authority = await fs.session("thread-7", authority=Authority.of(Principal("ann")))
    assert {handle.owner_id for handle in (by_principal, by_audience, by_authority)} == {"ann"}
    assert by_principal.audience.id == "ann" and by_principal.audience.members == ("ann",)
    assert [(row.owner_id, row.id) for row in (await fs.sessions()).rows] == [("ann", "thread-7")]


async def test_the_actor_is_no_part_of_the_owner(fs: AsyncVirtualFileSystem) -> None:
    """Mutant: store the session under its actor too, and a renamed assistant loses every conversation."""
    one = await fs.session("thread-7", principal="ann", actor="assistant")
    other = await fs.session("thread-7", principal="ann", actor="helper-bot")
    room = await fs.session("thread-7", audience=["bob", "ann"], actor="assistant")
    same_room = await fs.session("thread-7", audience=["ann", "bob"], actor="helper-bot")
    assert one.owner_id == other.owner_id == "ann"
    assert room.owner_id == same_room.owner_id and room.owner_id.startswith("audience:")
    assert (one.authority.actor.sub, other.authority.actor.sub) == ("assistant", "helper-bot")
    [first, second] = (await fs.sessions()).rows
    assert (first.actor, second.actor) == ("assistant", "assistant")
    assert second.members == ("ann", "bob")


async def test_an_audience_given_as_a_string_is_refused(fs: AsyncVirtualFileSystem) -> None:
    """Mutant: read the string letter by letter, and ``"ann"`` is the audience of ``a`` and ``n``."""
    with pytest.raises(ValidationError, match="audience is a list of principal ids") as refused:
        await fs.session("c", audience="ann")
    _invalid(refused)
    assert (await fs.sessions()).rows == ()


async def test_two_of_principal_audience_and_authority_are_refused(fs: AsyncVirtualFileSystem) -> None:
    ann = Authority.of(Principal("ann"))
    calls: list[dict[str, Any]] = [
        {"principal": "ann", "audience": ["ann"]},
        {"principal": "ann", "authority": ann},
        {"audience": ["ann"], "authority": ann},
    ]
    for call in calls:
        with pytest.raises(ValidationError, match="give principal, audience or authority, and only one") as refused:
            await fs.session("c", **call)
        _invalid(refused)


async def test_several_people_with_no_actor_are_refused(fs: AsyncVirtualFileSystem) -> None:
    with pytest.raises(ValidationError, match="a session for several principals names its actor") as refused:
        await fs.session("c", audience=["ann", "bob"])
    _invalid(refused)


async def test_the_anonymous_caller_is_refused_a_session() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    calls: list[dict[str, Any]] = [{}, {"authority": Authority.anonymous()}]
    for call in calls:
        with pytest.raises(ValidationError, match="an anonymous caller owns no session") as refused:
            await fs.session("c", **call)
        _invalid(refused)
    await fs.close()


async def test_an_actor_beside_an_authority_or_beside_none_of_the_three_is_refused(fs: AsyncVirtualFileSystem) -> None:
    with pytest.raises(ValidationError, match="an authority names its own actor"):
        await fs.session("c", authority=Authority.of(Principal("ann")), actor="bot")
    with pytest.raises(ValidationError, match="actor is given with principal or audience"):
        await fs.session("c", actor="bot")


async def test_an_unlawful_id_is_refused_by_its_arguments_name_and_never_its_value(fs: AsyncVirtualFileSystem) -> None:
    calls: list[tuple[dict[str, Any], str]] = [
        ({"principal": "group:secret"}, "principal"),
        ({"principal": "audience:9"}, "principal"),
        ({"audience": ["ann", "*"], "actor": "bot"}, "audience"),
        ({"principal": "ann", "actor": "anon"}, "actor"),
    ]
    for call, argument in calls:
        with pytest.raises(ValidationError, match=f"{argument} is not a lawful principal id") as refused:
            await fs.session("c", **call)
        _invalid(refused)
        assert "secret" not in str(refused.value)
    assert (await fs.sessions()).rows == ()


async def test_the_system_authoritys_first_call_takes_no_point_and_writes_no_audience(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant: take a point for the empty set, and every system session's first call waits on one lock."""
    points: list[str] = []
    serialize_on = KernelStore.serialize_on

    async def spied(store: KernelStore, transaction: Any, name: str) -> None:
        points.append(name)
        await serialize_on(store, transaction, name)

    monkeypatch.setattr(KernelStore, "serialize_on", spied)
    handle = await fs.session("c")
    assert (handle.owner_id, handle.audience.members) == ("system", ())
    assert points == []
    await fs.session("c", principal="ann")
    assert len(points) == 1 and points[0].startswith("vfs.audience:")
    assert [row.members for row in (await fs.sessions()).rows] == [(), ("ann",)]


# ---------------------------------------------------------------------------
# A session's audience
# ---------------------------------------------------------------------------


async def test_a_handles_audience_members_do_not_change_after_a_change_through_it(fs: AsyncVirtualFileSystem) -> None:
    room = await fs.session("c", audience=["ann", "bob"], actor="bot")
    added = await room.audience.add_member("cy")
    assert (added.id, added.members, added.added, added.removed) == (room.owner_id, ("ann", "bob", "cy"), ("cy",), ())
    assert room.audience.members == ("ann", "bob")
    removed = await room.audience.remove_member("bob")
    assert (removed.members, removed.removed) == (("ann", "cy"), ("bob",))
    whole = await room.audience.set_members(["dee", "ann"])
    assert (whole.members, whole.added, whole.removed) == (("ann", "dee"), ("dee",), ("cy",))
    assert (await fs.session("c", audience=["dee", "ann"], actor="bot")).owner_id == room.owner_id
    assert (await fs.session("c", audience=["ann", "bob"], actor="bot")).owner_id != room.owner_id


async def test_a_session_of_one_principal_takes_no_member(fs: AsyncVirtualFileSystem) -> None:
    """Mutant: let one principal's session take a member, and a private conversation is shared by one call."""
    for handle in (await fs.session("c", principal="ann"), await fs.session("c")):
        for change in (
            handle.audience.add_member("bob"),
            handle.audience.remove_member("ann"),
            handle.audience.set_members(["ann", "bob"]),
        ):
            with pytest.raises(
                ValidationError, match="takes no member; to share it, fork it to an audience"
            ) as refused:
                await change
            _invalid(refused)


async def test_a_member_is_a_lawful_principal_id(fs: AsyncVirtualFileSystem) -> None:
    room = await fs.session("c", audience=["ann", "bob"], actor="bot")
    with pytest.raises(ValidationError, match="principal is not a lawful principal id"):
        await room.audience.add_member("group:eng")
    with pytest.raises(ValidationError, match="principals is a list of principal ids"):
        await room.audience.set_members("ann")
    with pytest.raises(ValidationError, match="an audience holds 1 to 64 members"):
        await room.audience.set_members([])


# ---------------------------------------------------------------------------
# The reserved prefix, and a store that is away
# ---------------------------------------------------------------------------


async def test_no_grant_and_no_group_names_an_audience(fs: AsyncVirtualFileSystem) -> None:
    """Mutant: admit the prefix on a grant, and a right is given to a name no caller ever carries."""
    assert (await fs.write(path="/d/f.txt", content="x", parents=True)).success is True
    for refused in (
        await fs.grant("/d", "audience:1", "read"),
        await fs.add_member("audience:1", "ann"),
        await fs.add_member("eng", "audience:1"),
    ):
        assert refused.success is False
        assert refused.errors[0].kind is ErrorKind.invalid
    assert [
        row.principal_id for row in (await fs.grants("/d")).grants or () if row.principal_id.startswith("audience")
    ] == []


async def test_a_store_that_is_away_raises_its_own_error_from_each_call(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    room = await fs.session("c", audience=["ann", "bob"], actor="bot")
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    monkeypatch.setattr(KernelStore, "query", refuse)
    monkeypatch.setattr(KernelStore, "commit", refuse)
    for call in (
        fs.session("other", principal="ann"),
        room.audience.add_member("cy"),
        fs.sessions(),
        fs.remove_session("ann", "c"),
    ):
        with pytest.raises(VFSError, match="the store is away") as raised:
            await call
        assert type(raised.value) is VFSError
        assert raised.value.result is not None and raised.value.result.errors[0].kind is ErrorKind.unavailable
