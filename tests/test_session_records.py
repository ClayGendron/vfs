"""What a stored session is named by: the owner id, the set digest, the window, and each checked argument."""

from __future__ import annotations

import dataclasses
import hashlib
from datetime import timedelta

import pytest

from vfs.authority import Authority, Principal
from vfs.exceptions import NotFoundError, ValidationError, VFSError, WriteConflictError
from vfs.results import ErrorKind, classified
from vfs.session_records import (
    AUDIENCE_DIGEST_DOMAIN,
    SESSION_LIFETIME,
    SESSION_USE_WINDOW,
    SESSIONS_PAGE_DEFAULT,
    Rewind,
    SessionParent,
    SessionRef,
    audience_bound_refusal,
    audience_digest,
    audience_id,
    audience_key_of,
    audience_refusal,
    check_fork,
    checked_lifetime,
    checked_owner,
    checked_page,
    checked_removal,
    lawful_owner_id,
    not_found,
    owner_id_of,
    people_of,
    refusal_of,
    session_caller,
    system_alone,
    unavailable,
    use_window,
)

ANN = Authority.of(Principal("ann"))


def _kind(refused: pytest.ExceptionInfo[VFSError]) -> str:
    assert refused.value.result is not None
    [error] = refused.value.result.errors
    return error.kind


# ---------------------------------------------------------------------------
# The name of a session
# ---------------------------------------------------------------------------


def test_a_digest_is_the_same_for_one_set_in_any_order_and_differs_for_another() -> None:
    """Mutant: hash the list as given, and the people of one conversation in another order make a second audience."""
    one = audience_digest(["bob", "ann"])
    assert one == audience_digest(["ann", "bob", "ann"]) == audience_digest(("ann", "bob"))
    assert one != audience_digest(["ann", "bob", "cy"])
    assert one != audience_digest(["ann,bob"])
    text = '["' + AUDIENCE_DIGEST_DOMAIN + '",["ann","bob"]]'
    assert one == hashlib.sha256(text.encode()).hexdigest()
    assert len(one) == 64 and one == one.lower()
    assert audience_digest(["é"]) == hashlib.sha256(f'["{AUDIENCE_DIGEST_DOMAIN}",["é"]]'.encode()).hexdigest()


def test_the_window_is_an_hour_or_half_a_shorter_lifetime() -> None:
    assert use_window(None) == SESSION_USE_WINDOW == timedelta(hours=1)
    assert use_window(SESSION_LIFETIME) == timedelta(hours=1)
    assert use_window(timedelta(hours=2)) == timedelta(hours=1)
    assert use_window(timedelta(minutes=30)) == timedelta(minutes=15)


def test_an_audiences_owner_id_is_the_prefix_and_its_key_and_reads_back() -> None:
    assert audience_id(7) == "audience:7"
    assert audience_key_of("audience:7") == 7
    assert audience_key_of("audience:" + "9" * 19) == int("9" * 19)
    for unlawful in (
        "ann",
        "audience:",
        "audience:07",
        "audience:-1",
        "audience:1.0",
        "audience:" + "1" * 20,
        "audience:٣",
    ):
        assert audience_key_of(unlawful) is None, unlawful


def test_an_owner_id_is_the_system_a_principal_or_an_audience() -> None:
    assert [lawful_owner_id(owner) for owner in ("system", "ann", "audience:3")] == [True, True, True]
    assert [lawful_owner_id(owner) for owner in ("audience:x", "group:eng", "*", "", 3, None)] == [False] * 6
    assert owner_id_of(Authority.system()) == "system"
    assert owner_id_of(ANN) == "ann"
    assert owner_id_of(Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("bot"))) is None
    assert SessionRef("ann", "c", None, ("ann",), "ann").scope == ("ann", "c")


def test_session_lifetime_is_none_or_a_timedelta_above_zero() -> None:
    assert checked_lifetime(None) is None
    assert checked_lifetime(timedelta(seconds=1)) == timedelta(seconds=1)
    for unlawful in (timedelta(0), timedelta(seconds=-1), 3600, "1h"):
        with pytest.raises(ValueError, match="session_lifetime must be None or a timedelta greater than zero"):
            checked_lifetime(unlawful)


# ---------------------------------------------------------------------------
# Who a session is for
# ---------------------------------------------------------------------------


def test_a_principal_acts_for_itself_or_through_its_actor() -> None:
    alone = session_caller(authority=None, principal="ann", audience=None, actor=None, default=None)
    assert (alone.subject_names, alone.actor.sub) == (("ann",), "ann")
    acted = session_caller(authority=None, principal="ann", audience=None, actor="bot", default=None)
    assert (acted.subject_names, acted.actor.sub, acted.actor.kind) == (("ann",), "bot", "service")
    room = session_caller(authority=None, principal=None, audience=["bob", "ann", "bob"], actor="bot", default=None)
    assert room.subject_names == ("ann", "bob")
    one = session_caller(authority=None, principal=None, audience=("ann",), actor=None, default=None)
    assert one.subject_names == ("ann",)
    assert session_caller(authority=ANN, principal=None, audience=None, actor=None, default=None) is ANN
    assert session_caller(authority=None, principal=None, audience=None, actor=None, default=ANN) is ANN


@pytest.mark.parametrize(
    ("arguments", "words"),
    [
        ({"principal": "ann", "audience": ["ann"]}, "give principal, audience or authority, and only one"),
        ({"principal": "ann", "authority": ANN}, "give principal, audience or authority, and only one"),
        ({"audience": ["ann"], "authority": ANN}, "give principal, audience or authority, and only one"),
        ({"audience": "ann"}, "audience is a list of principal ids"),
        ({"audience": {"ann", "bob"}}, "audience is a list of principal ids"),
        ({"audience": []}, "an audience holds 1 to 64 principals"),
        ({"audience": [f"p{n}" for n in range(65)], "actor": "bot"}, "an audience holds 1 to 64 principals"),
        ({"audience": ["ann", "bob"]}, "a session for several principals names its actor"),
        ({"actor": "bot"}, "actor is given with principal or audience"),
        ({"authority": ANN, "actor": "bot"}, "an authority names its own actor"),
        ({"principal": "group:eng"}, "principal is not a lawful principal id"),
        ({"principal": "audience:1"}, "principal is not a lawful principal id"),
        ({"principal": 7}, "principal is not a lawful principal id"),
        ({"audience": ["ann", "secret value\n"]}, "audience is not a lawful principal id"),
        ({"principal": "ann", "actor": "system"}, "actor is not a lawful principal id"),
        ({"authority": Authority.anonymous()}, "an anonymous caller owns no session"),
        ({}, "an anonymous caller owns no session"),
    ],
)
def test_each_unlawful_call_is_refused_by_its_arguments_name_and_never_its_value(
    arguments: dict[str, object], words: str
) -> None:
    """Mutant: echo the value, and a refusal carries a name the caller may not be shown."""
    call: dict[str, object] = {"authority": None, "principal": None, "audience": None, "actor": None, "default": None}
    with pytest.raises(ValidationError, match=words) as refused:
        session_caller(**{**call, **arguments})  # ty: ignore[invalid-argument-type]
    assert _kind(refused) is ErrorKind.invalid
    assert "secret value" not in str(refused.value)


def test_an_authority_of_the_wrong_type_is_a_type_error() -> None:
    with pytest.raises(TypeError, match="authority must be an Authority, got str"):
        session_caller(authority="ann", principal=None, audience=None, actor=None, default=None)  # ty: ignore[invalid-argument-type]


def test_people_are_a_list_of_lawful_ids_sorted_and_distinct() -> None:
    assert people_of(["bob", "ann", "bob"], "principals") == ("ann", "bob")
    assert people_of((), "principals") == ()
    with pytest.raises(ValidationError, match="principals is a list of principal ids"):
        people_of("ann", "principals")
    with pytest.raises(ValidationError, match="principals is not a lawful principal id"):
        people_of(["ann", "*"], "principals")


# ---------------------------------------------------------------------------
# The system's two calls
# ---------------------------------------------------------------------------


def test_only_the_system_passes_and_each_call_has_its_own_words() -> None:
    system_alone(Authority.system(), "sessions")
    for op, words in (
        ("sessions", "only the system authority lists sessions"),
        ("remove_session", "removes a session"),
    ):
        for caller in (ANN, Authority.anonymous()):
            with pytest.raises(WriteConflictError, match=words) as refused:
                system_alone(caller, op)
            assert _kind(refused) is ErrorKind.permission_denied


def test_both_filters_a_bad_after_and_a_bad_limit_are_each_refused() -> None:
    assert checked_page(None, None, None, None) == (None, None, 0, SESSIONS_PAGE_DEFAULT)
    assert checked_page("audience:3", None, "12", 5) == ("audience:3", None, 12, 5)
    assert checked_page(None, "ann", None, 2**31 - 1) == (None, "ann", 0, 2**31 - 1)
    refusals: list[tuple[tuple[object, object, object, object], str]] = [
        (("ann", "ann", None, None), "give owner or subject, not both"),
        (("group:eng", None, None, None), "owner is an owner id as a listing shows it"),
        ((None, "audience:1", None, None), "subject is not a lawful principal id"),
        ((None, None, 12, None), "after is a value a page returned"),
        ((None, None, "0", None), "after is a value a page returned"),
        ((None, None, "-3", None), "after is a value a page returned"),
        ((None, None, "x", None), "after is a value a page returned"),
        ((None, None, None, 0), "limit is an int from 1 to 2147483647"),
        ((None, None, None, True), "limit is an int from 1 to 2147483647"),
        ((None, None, None, 2**31), "limit is an int from 1 to 2147483647"),
        ((None, None, None, "5"), "limit is an int from 1 to 2147483647"),
    ]
    for arguments, words in refusals:
        with pytest.raises(ValidationError, match=words) as refused:
            checked_page(*arguments)
        assert _kind(refused) is ErrorKind.invalid


def test_a_removal_checks_its_owner_and_its_id() -> None:
    assert checked_removal("system", "c") == ("system", "c")
    assert checked_owner("audience:9", op="remove_session") == "audience:9"
    with pytest.raises(ValidationError, match="owner is an owner id as a listing shows it"):
        checked_removal("audience:x", "c")
    with pytest.raises(ValidationError):
        checked_removal("ann", "a/b")
    with pytest.raises(TypeError, match="a session id is a str"):
        checked_removal("ann", 7)


# ---------------------------------------------------------------------------
# An audience's bounds, and the exceptions
# ---------------------------------------------------------------------------


def test_only_a_recorded_audience_takes_a_member_and_it_holds_one_to_sixty_four() -> None:
    audience_refusal(SessionRef("audience:1", "c", 1, ("ann", "bob"), "bot"))
    for own in (SessionRef("ann", "c", None, ("ann",), "ann"), SessionRef("system", "c", None, (), "system")):
        with pytest.raises(ValidationError, match="a session of one principal is that principal's own") as refused:
            audience_refusal(own)
        assert _kind(refused) is ErrorKind.invalid
    audience_bound_refusal(1)
    audience_bound_refusal(64)
    for count in (0, 65):
        with pytest.raises(ValidationError, match="an audience holds 1 to 64 members"):
            audience_bound_refusal(count)


def test_each_exception_is_of_the_class_its_kind_maps_to() -> None:
    waiting = unavailable("try again", retryable=True)
    assert type(waiting) is VFSError
    assert waiting.result is not None and waiting.result.errors[0].retryable is True
    assert unavailable("stuck", retryable=False).result.errors[0].retryable is False  # ty: ignore[missing-attribute]
    assert isinstance(not_found("gone", op="audience"), NotFoundError)
    assert isinstance(refusal_of(classified(ErrorKind.exists, detail="twin")), WriteConflictError)


# ---------------------------------------------------------------------------
# What a rewind removed
# ---------------------------------------------------------------------------


def test_a_rewind_takes_its_fields_by_keyword_only_and_is_frozen() -> None:
    removed = Rewind(before_turn="msg_3", turns=2, stamps=5)

    assert (removed.before_turn, removed.turns, removed.stamps) == ("msg_3", 2, 5)
    assert removed == Rewind(stamps=5, turns=2, before_turn="msg_3")
    assert [field.name for field in dataclasses.fields(removed)] == ["before_turn", "turns", "stamps"]
    with pytest.raises(TypeError):
        Rewind("msg_3", 2, 5)  # ty: ignore[missing-argument, too-many-positional-arguments]
    with pytest.raises(dataclasses.FrozenInstanceError):
        removed.turns = 3  # ty: ignore[invalid-assignment]


# ---------------------------------------------------------------------------
# A fork
# ---------------------------------------------------------------------------


def test_where_a_fork_came_from_is_frozen_and_compares_by_its_four_fields() -> None:
    parent = SessionParent(owner_id="audience:1", id="thread-7", before_turn=None, number=5)

    assert parent == SessionParent("audience:1", "thread-7", None, 5)
    assert [field.name for field in dataclasses.fields(parent)] == ["owner_id", "id", "before_turn", "number"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        parent.number = 6  # ty: ignore[invalid-assignment]
    assert SessionRef("ann", "c", None, ("ann",), "bot").parent is None


FORKS = {
    "the same people under another id": (("ann", "bob"), ("ann", "bob"), "d", None),
    "one of the people": (("ann", "bob"), ("ann",), "c", None),
    "people who share one": (("ann", "bob"), ("bob", "cy"), "c", None),
    "the system to the system": ((), (), "d", None),
    "the system to a person": ((), ("ann",), "d", "only to the system"),
    "a person to the system": (("ann",), (), "d", "only to the system"),
    "people who share none": (("ann", "bob"), ("cy",), "d", "share none"),
    "the same people under the same id": (("ann",), ("ann",), "c", "its own name"),
    "the system under the same id": ((), (), "c", "its own name"),
}


@pytest.mark.parametrize("case", FORKS)
def test_a_fork_goes_to_people_who_share_a_person_and_never_onto_its_own_name(case: str) -> None:
    old, new, id, refused = FORKS[case]
    parent = SessionRef("owner", "c", None, old, "bot")
    actor = Principal("bot", kind="service")
    caller = Authority.on_behalf_of({Principal(name) for name in new}, actor=actor) if new else Authority.system()

    if refused is None:
        check_fork(parent, caller, id)
        return
    with pytest.raises(ValidationError, match=refused) as raised:
        check_fork(parent, caller, id)
    assert raised.value.result is not None and raised.value.result.ops == ("fork",)
    assert [error.kind for error in raised.value.result.errors] == [ErrorKind.invalid]
