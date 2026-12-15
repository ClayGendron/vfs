"""The authority value: the five construction doors, the invariants they
enforce, the door token that closes the constructor, the door that turns
verified token claims into an authority, the derived owner, the reserved
names, and the caller a call runs as."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import logging
import pickle
import re
import sys
import unicodedata
from pathlib import Path as FsPath
from types import FunctionType
from typing import Any
from unittest import mock

import pytest

import vfs.authority as authority_mod
from vfs.authority import (
    _DOOR,
    _DOORS,
    ANONYMOUS_NAME,
    ATTEST_MEMBERS_SCOPE,
    MAX_PRINCIPAL_ID_LENGTH,
    MAX_SUBJECTS,
    MAX_TOKEN_BYTES,
    SYSTEM_NAME,
    Authority,
    Narrowing,
    Principal,
    authority_from_attestation,
    authority_from_token,
    caller_for,
    lawful_name,
    owner_for,
    owner_key,
    owner_refusal,
    principal_id,
    warn_if_system_default,
)
from vfs.results import ErrorKind, ResultError, classified
from vfs.storage.backends.database.rights import _lawful_principal, membership_refusal

RESERVED_OWNERS = ("*", "anon", "system", "group:eng", "", "   ")

ALICE = Principal("alice")
BOB = Principal("bob")
BOT = Principal("bot", kind="service", scopes=frozenset({"files:read"}))


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------


def test_a_principal_is_a_frozen_hashable_value() -> None:
    assert Principal("alice") == ALICE
    assert hash(Principal("alice")) == hash(ALICE)
    assert ALICE.kind == "user" and ALICE.scopes == frozenset()
    assert BOT.is_system is False
    with pytest.raises(AttributeError):
        ALICE.sub = "mallory"  # ty: ignore[invalid-assignment]


@pytest.mark.parametrize("sub", ["", "   "])
def test_a_principal_needs_a_name(sub: str) -> None:
    with pytest.raises(ValueError, match="non-empty sub"):
        Principal(sub)


@pytest.mark.parametrize(("name", "kind"), [(SYSTEM_NAME, "system"), (ANONYMOUS_NAME, "anonymous")])
def test_the_reserved_names_are_reserved_both_ways(name: str, kind: str) -> None:
    # A user cannot take a reserved name; a reserved kind takes no other.
    with pytest.raises(ValueError, match="reserved"):
        Principal(name)
    with pytest.raises(ValueError, match="reserved"):
        Principal("root", kind=kind)  # ty: ignore[invalid-argument-type]
    with pytest.raises(ValueError, match="reserved"):
        Principal(SYSTEM_NAME if kind == "anonymous" else ANONYMOUS_NAME, kind=kind)  # ty: ignore[invalid-argument-type]
    assert Principal(name, kind=kind).kind == kind  # ty: ignore[invalid-argument-type]


# ---------------------------------------------------------------------------
# Authority — the four doors
# ---------------------------------------------------------------------------


def test_of_is_a_subject_acting_as_itself() -> None:
    authority = Authority.of(ALICE, source_identity="issuer|alice")
    assert authority.subjects == frozenset({ALICE})
    assert authority.actor == ALICE
    assert authority.provenance == "constructed"
    assert authority.narrowing is Narrowing.NONE
    assert authority.source_identity == "issuer|alice"
    assert authority.is_system is False


def test_on_behalf_of_is_a_set_with_an_actor() -> None:
    authority = Authority.on_behalf_of({ALICE, BOB}, actor=BOT)
    assert authority.subjects == frozenset({ALICE, BOB})
    assert authority.actor == BOT
    assert authority.subject_names == ("alice", "bob")
    assert authority.provenance == "constructed"


def test_system_is_the_marked_exception() -> None:
    authority = Authority.system()
    assert authority.is_system is True
    assert authority.subjects == frozenset()
    assert authority.subject_names == ()
    assert authority.provenance == "system"
    assert authority == Authority.system()


def test_anonymous_is_nobody_by_name() -> None:
    nobody = Authority.anonymous()
    assert nobody.is_anonymous is True and nobody.is_system is False
    assert nobody.actor.sub == ANONYMOUS_NAME and nobody.subject_names == (ANONYMOUS_NAME,)
    assert nobody.provenance == "constructed"
    assert nobody == Authority.anonymous()


def test_an_authority_is_hashable_and_equal_by_value() -> None:
    one = Authority.on_behalf_of({ALICE, BOB}, actor=BOT)
    two = Authority.on_behalf_of({BOB, ALICE}, actor=BOT)
    assert one == two and hash(one) == hash(two)
    assert len({one, two, Authority.of(ALICE)}) == 2


# ---------------------------------------------------------------------------
# Invariants at construction
# ---------------------------------------------------------------------------


def test_the_subject_set_is_non_empty_unless_the_actor_is_system() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        Authority.on_behalf_of(set(), actor=BOT)


def test_the_system_principal_is_never_a_subject() -> None:
    with pytest.raises(ValueError, match="never a subject"):
        Authority.on_behalf_of({Principal(SYSTEM_NAME, kind="system")}, actor=BOT)
    with pytest.raises(ValueError, match="never a subject"):
        Authority.of(Principal(SYSTEM_NAME, kind="system"))


def test_the_system_actor_acts_for_no_subject() -> None:
    with pytest.raises(ValueError, match="no subject"):
        Authority.on_behalf_of({ALICE}, actor=Principal(SYSTEM_NAME, kind="system"))


def test_the_system_provenance_goes_with_the_system_actor_and_nothing_else() -> None:
    # Provenance is a claim; the one claim a shape can check is this one.
    with pytest.raises(ValueError, match="system provenance"):
        Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="system", door=_DOOR)
    with pytest.raises(ValueError, match="system provenance"):
        Authority(
            subjects=frozenset(), actor=Principal(SYSTEM_NAME, kind="system"), provenance="constructed", door=_DOOR
        )


def test_the_anonymous_principal_has_exactly_one_shape() -> None:
    nobody = Principal(ANONYMOUS_NAME, kind="anonymous")
    with pytest.raises(ValueError, match="sole subject"):
        Authority.on_behalf_of({nobody, ALICE}, actor=BOT)
    with pytest.raises(ValueError, match="sole subject"):
        Authority.on_behalf_of({ALICE}, actor=nobody)
    with pytest.raises(ValueError, match="sole subject"):
        Authority.on_behalf_of({nobody}, actor=BOT)


def test_the_set_is_bounded() -> None:
    crowd = {Principal(f"p{i}") for i in range(MAX_SUBJECTS)}
    assert len(Authority.on_behalf_of(crowd, actor=BOT).subjects) == MAX_SUBJECTS
    with pytest.raises(ValueError, match=f"at most {MAX_SUBJECTS}"):
        Authority.on_behalf_of(crowd | {Principal("one-more")}, actor=BOT)


# ---------------------------------------------------------------------------
# The door
# ---------------------------------------------------------------------------


def _names_every_door(refusal: pytest.ExceptionInfo[TypeError]) -> bool:
    return all(door in str(refusal.value) for door in _DOORS)


def test_a_bare_authority_raises_a_type_error_naming_every_door() -> None:
    """A constructor that admits a call without the module's token, or a door missing from ``_DOORS``, fails here."""
    bare_calls = (
        lambda: Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge"),
        lambda: Authority(frozenset({ALICE}), ALICE, "edge"),
        lambda: Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge", door=None),
        lambda: Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge", door=object()),
        lambda: Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge", door=mock.ANY),
    )
    for bare in bare_calls:
        with pytest.raises(TypeError) as refusal:
            bare()
        assert _names_every_door(refusal)
    public_classmethods = {
        name for name, value in vars(Authority).items() if isinstance(value, classmethod) and not name.startswith("_")
    }
    prefixed = {entry.removeprefix("Authority.") for entry in _DOORS if entry.startswith("Authority.")}
    assert public_classmethods <= prefixed
    assert all(isinstance(vars(Authority).get(name), (classmethod, FunctionType)) for name in prefixed)


def test_the_door_is_checked_before_the_shape() -> None:
    """Checking the six shape rules before the token turns a bare call with a bad shape into a ``ValueError``."""
    with pytest.raises(TypeError) as refusal:
        Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="system")
    assert _names_every_door(refusal)


def test_replace_is_refused_like_a_bare_construction() -> None:
    """``dataclasses.replace`` calls the constructor without the token; a check it slips past fails here."""
    for change in ({"source_identity": "x"}, {}):
        with pytest.raises(TypeError) as refusal:
            dataclasses.replace(Authority.of(ALICE), **change)
        assert _names_every_door(refusal)


@pytest.mark.skipif(sys.version_info < (3, 13), reason="copy.replace exists from Python 3.13")
def test_copy_replace_is_refused_like_a_bare_construction() -> None:
    with pytest.raises(TypeError) as refusal:
        copy.replace(Authority.of(ALICE))  # ty: ignore[missing-attribute]
    assert _names_every_door(refusal)


def test_copy_and_pickle_round_trip_every_door() -> None:
    """A restore that asks for the token, or a ``__reduce__`` that rebuilds through the constructor, breaks a trip."""
    values = (
        Authority.of(ALICE),
        Authority.on_behalf_of({ALICE}, actor=ALICE),
        Authority.system(),
        Authority.anonymous(),
        Authority.on_behalf_of({ALICE, BOB}, actor=BOT, source_identity="issuer|bot"),
    )
    trips = [
        (value, restored)
        for value in values
        for restored in (
            copy.copy(value),
            copy.deepcopy(value),
            *(pickle.loads(pickle.dumps(value, protocol)) for protocol in range(pickle.HIGHEST_PROTOCOL + 1)),
        )
    ]
    assert len(trips) == len(values) * (pickle.HIGHEST_PROTOCOL + 3)
    for value, restored in trips:
        assert restored == value and hash(restored) == hash(value) and type(restored) is Authority


def test_the_door_is_not_a_field() -> None:
    """Making the token a field puts it in equality, the hash, ``repr`` and every pickle."""
    names = ("subjects", "actor", "provenance", "narrowing", "source_identity", "session_folder")
    assert tuple(f.name for f in dataclasses.fields(Authority)) == names
    assert tuple(Authority.__slots__) == names
    assert "door" not in repr(Authority.system())


def test_a_subclass_of_authority_is_refused() -> None:
    """With no hook, a subclass whose ``__post_init__`` skips the parent's builds ``edge`` with no token."""
    with pytest.raises(TypeError) as refusal:

        class Forger(Authority):
            __slots__ = ()

            def __post_init__(self, door: object) -> None:
                pass

        Forger(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge")
    assert _names_every_door(refusal)
    with pytest.raises(TypeError) as refusal:

        @dataclasses.dataclass(frozen=True, slots=True)
        class Plain(Authority):
            pass

    assert _names_every_door(refusal)


# ---------------------------------------------------------------------------
# Ownership derives from the subjects
# ---------------------------------------------------------------------------


def test_one_subject_owns_what_it_makes() -> None:
    assert Authority.of(ALICE).owner_subject == "alice"
    assert owner_for(Authority.of(ALICE)) == "alice"
    # The app path ignores whatever the payload declared.
    assert owner_for(Authority.of(ALICE), declared="mallory") == "alice"


def test_a_set_owns_nothing_and_the_container_governs() -> None:
    together = Authority.on_behalf_of({ALICE, BOB}, actor=BOT)
    assert together.owner_subject is None
    assert owner_for(together, declared="alice") is None


def test_the_system_actor_stamps_the_declared_owner() -> None:
    assert Authority.system().owner_subject is None
    assert owner_for(Authority.system(), declared="alice") == "alice"
    assert owner_for(Authority.system()) is None


def test_anonymous_owns_nothing() -> None:
    # Else every anonymous caller would own every anonymous row.
    assert Authority.anonymous().owner_subject is None
    assert owner_for(Authority.anonymous(), declared="alice") is None


def test_no_authority_stamps_nothing() -> None:
    assert owner_for(None, declared="alice") is None


@pytest.mark.parametrize("declared", RESERVED_OWNERS)
def test_a_reserved_name_can_own_no_row(declared: str) -> None:
    # Everyone, a group, the anonymous principal and the system actor name grant rows or
    # principals that own nothing, so a row stamped with one would be owned by no one real.
    assert owner_refusal(declared) is not None
    assert repr(declared) in (owner_refusal(declared) or "")
    assert owner_for(Authority.system(), declared=declared) is None


@pytest.mark.parametrize("declared", [None, "alice", "carol", "systems", "anonymous", "groups", "eng:group"])
def test_any_other_owner_is_admitted(declared: str | None) -> None:
    assert owner_refusal(declared) is None


# ---------------------------------------------------------------------------
# The owner key
# ---------------------------------------------------------------------------


def test_the_owner_key_is_64_hex_characters() -> None:
    key = owner_key(Authority.of(ALICE))
    assert len(key) == 64 and set(key) <= set("0123456789abcdef")


def test_the_owner_key_ignores_order_kind_scopes_and_repeats() -> None:
    """Mutant: hash the principals' kinds or scopes, or keep a repeated name, and one caller is two owners."""
    one = Authority.on_behalf_of({ALICE, BOB}, actor=BOT)
    rescoped_bob = Principal("bob", kind="service", scopes=frozenset({"x"}))
    other = Authority.on_behalf_of({rescoped_bob, Principal("alice"), BOB}, actor=Principal("bot"))
    assert len(other.subjects) == 3
    assert other.subject_names == ("alice", "bob")
    assert {owner_key(one), owner_key(other)} == {owner_key(one)}


def test_a_joined_subject_is_another_owner() -> None:
    pair = Authority.on_behalf_of({ALICE}, actor=BOT)
    trio = Authority.on_behalf_of({ALICE, BOB}, actor=BOT)
    assert len({owner_key(pair), owner_key(trio)}) == 2


def test_names_that_join_alike_do_not_collide() -> None:
    """Mutant: join the names with ``:``, and actor ``a:b`` for ``c`` meets actor ``a`` for ``b:c``."""
    first = Authority.on_behalf_of({Principal("c")}, actor=Principal("a:b"))
    second = Authority.on_behalf_of({Principal("b:c")}, actor=Principal("a"))
    assert len({owner_key(first), owner_key(second)}) == 2


def test_the_owner_key_takes_any_name() -> None:
    for name in ("ada", "alice smith", chr(0x1F600), "\u5c71\u7530", "x" * MAX_PRINCIPAL_ID_LENGTH):
        assert len(owner_key(Authority.of(Principal(name)))) == 64


def test_the_owner_key_hashes_utf8_characters_unnormalized() -> None:
    """Mutant: normalize NFC/NFD or hash ASCII JSON escapes, and two names collide or the digest changes."""
    nfc = Authority.of(Principal("caf\u00e9"))
    nfd = Authority.of(Principal("cafe\u0301"))
    assert len({owner_key(nfc), owner_key(nfd)}) == 2
    astral = chr(0x1F600)
    expected = hashlib.sha256(f'["vfs.owner.v1","{astral}",["{astral}"]]'.encode()).hexdigest()
    assert owner_key(Authority.of(Principal(astral))) == expected


def test_every_authority_has_an_owner_key() -> None:
    anonymous, system = owner_key(Authority.anonymous()), owner_key(Authority.system())
    assert len(anonymous) == 64 and len(system) == 64
    assert anonymous != system


def test_the_owner_key_is_pinned() -> None:
    """Mutant: change the domain, the separators or the order of the encoding, and the literal differs."""
    expected = "c89785ff169d1036d93fffc2def73fe29597cba670397ba904dc4cf1d0ccdd55"
    assert owner_key(Authority.of(Principal("ada"))) == expected


# ---------------------------------------------------------------------------
# The caller a call runs as
# ---------------------------------------------------------------------------


def test_a_named_authority_is_the_caller_and_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    alice = Authority.of(ALICE)
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        assert caller_for(alice, Authority.system(), op="read") is alice
    assert caplog.records == []


def test_a_call_that_names_no_one_falls_back_to_the_default_at_debug(caplog: pytest.LogCaptureFixture) -> None:
    system = Authority.system()
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        assert caller_for(None, system, op="write") is system
    [record] = caplog.records
    assert (record.name, record.levelno) == ("vfs.authority", logging.DEBUG)
    assert "write" in record.getMessage() and "system" in record.getMessage()


def test_the_fallback_record_names_the_actors_kind_and_never_its_name(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        caller_for(None, Authority.of(Principal("alice@example.com")), op="read")
    [record] = caplog.records
    assert "user" in record.getMessage() and "alice" not in record.getMessage()


def test_with_no_default_the_caller_is_anonymous_and_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        assert caller_for(None, None, op="read") == Authority.anonymous()
    assert caplog.records == []


def test_a_system_default_is_warned_of_once(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        warn_if_system_default(Authority.system())
    [record] = caplog.records
    assert (record.name, record.levelno) == ("vfs.authority", logging.WARNING)
    assert "default_authority" in record.getMessage()


@pytest.mark.parametrize("default", [None, Authority.of(ALICE), Authority.anonymous()], ids=["none", "alice", "anon"])
def test_any_other_default_warns_nothing(default: Authority | None, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="vfs"):
        warn_if_system_default(default)
    assert caplog.records == []


# ---------------------------------------------------------------------------
# Verified token claims
# ---------------------------------------------------------------------------

ISSUER = "https://issuer.test"
LAWFUL: dict[str, Any] = {"iss": ISSUER, "aud": "https://vfs.test/mcp", "exp": 4_000_000_000, "sub": "member-7"}
INVALID_IDENTITY = classified(ErrorKind.invalid, detail="invalid token identity")
MEMBER = Principal("member-7")
WORKER = Principal("worker", kind="service")

# The direct-claims half of the twelve cases: the change to a lawful mapping, the subject, and the actor (None: itself).
CLAIM_CASES: dict[str, tuple[dict[str, Any], Principal | None, Principal | None]] = {
    "1-plain": ({}, MEMBER, None),
    "2-service-scoped": (
        {"kind": "service", "scope": "read run read"},
        Principal("member-7", kind="service", scopes=frozenset({"read", "run"})),
        None,
    ),
    "3-delegated": ({"act": {"sub": "worker", "kind": "service", "act": {"sub": "prior"}}}, MEMBER, WORKER),
    "4-ignored-claims": ({"groups": ["group:private"], "name": "Display", "provenance": "system"}, MEMBER, None),
    "5-system": ({"sub": SYSTEM_NAME}, None, None),
    "6-anon": ({"sub": ANONYMOUS_NAME}, None, None),
    "7-everyone": ({"sub": "*"}, None, None),
    "8-group": ({"sub": "group:private"}, None, None),
    "9-system-actor": ({"act": {"sub": SYSTEM_NAME}}, None, None),
}


def _claims(**changes: Any) -> dict[str, Any]:
    return {**LAWFUL, **changes}


def _without(name: str) -> dict[str, Any]:
    return {key: value for key, value in LAWFUL.items() if key != name}


@pytest.mark.parametrize(("change", "subject", "actor"), CLAIM_CASES.values(), ids=CLAIM_CASES.keys())
def test_verified_claims_build_the_expected_authority(
    change: dict[str, Any], subject: Principal | None, actor: Principal | None
) -> None:
    built = authority_from_token(_claims(**change))
    if subject is None:
        assert built == INVALID_IDENTITY
        return
    assert isinstance(built, Authority)
    assert built.subjects == frozenset({subject})
    assert built.actor == (subject if actor is None else actor)
    assert (built.source_identity, built.provenance, built.narrowing) == ("member-7", "edge", Narrowing.NONE)
    assert built.subject_names == ("member-7",)


def test_the_ignored_claims_give_the_very_authority_of_their_absence() -> None:
    plain = authority_from_token(dict(LAWFUL))
    noisy = {
        "groups": ["group:private", {"nested": [None]}],
        "name": {"given": ["Display"]},
        "provenance": "system",
        "sponsor": "boss",
        "members": [[[]]],
        "source_identity": "someone-else",
        "jti": 7,
    }
    assert authority_from_token(_claims(**noisy)) == plain
    assert hash(authority_from_token(_claims(**noisy))) == hash(plain)


_OVER_LONG = "x" * (MAX_PRINCIPAL_ID_LENGTH + 1)
_BAD_IDS: tuple[object, ...] = (None, "", "   ", 7, ["member-7"], "a\x00b", "a\ud800b", _OVER_LONG, "system", "anon")
_BAD_IDS += ("*", "group:", "group:private", "a\nb", "a\tb", "\u200b", "ali\u200bce", "alice ", " alice", "ali\u00a0ce")
_BAD_IDS += ("a\u202eb", "a\u2028b")
_BAD_KINDS: tuple[object, ...] = (None, "admin", "system", "anonymous", "User", 3)
_BAD_SCOPES: tuple[object, ...] = (5, None, ["read"], "", " read", "read ", "read  run", 'a"b', "a\\b", "caf\u00e9")
_BAD_SCOPES += ("a\tb", "a" * (MAX_TOKEN_BYTES + 1))

INVALID_CLAIMS: dict[str, object] = {
    "not-a-mapping": ["sub", "member-7"],
    "a-string": "member-7",
    "none": None,
    "sub-absent": _without("sub"),
    **{f"sub-{n}": _claims(sub=value) for n, value in enumerate(_BAD_IDS)},
    **{f"act-sub-{n}": _claims(act={"sub": value}) for n, value in enumerate(_BAD_IDS)},
    **{f"kind-{n}": _claims(kind=value) for n, value in enumerate(_BAD_KINDS)},
    **{f"act-kind-{n}": _claims(act={"sub": "worker", "kind": value}) for n, value in enumerate(_BAD_KINDS)},
    **{f"scope-{n}": _claims(scope=value) for n, value in enumerate(_BAD_SCOPES)},
    "act-null": _claims(act=None),
    "act-list": _claims(act=[{"sub": "worker"}]),
    "act-string": _claims(act="worker"),
    "act-sub-absent": _claims(act={"kind": "service"}),
    "act-foreign-issuer": _claims(act={"sub": "worker", "iss": "https://elsewhere.test"}),
    "act-issuer-without-top-issuer": {**_without("iss"), "act": {"sub": "worker", "iss": ISSUER}},
    "act-issuer-not-a-string": _claims(act={"sub": "worker", "iss": [ISSUER]}),
}


@pytest.mark.parametrize("claims", INVALID_CLAIMS.values(), ids=INVALID_CLAIMS.keys())
def test_invalid_principal_claims_return_one_classified_refusal(claims: Any) -> None:
    # Whole equality: the one refusal carries no claim value, no path and no source.
    refused = authority_from_token(claims)
    assert isinstance(refused, ResultError)
    assert refused == INVALID_IDENTITY
    assert (refused.path, refused.source, refused.data) == (None, None, None)


def test_a_reserved_kind_never_yields_a_system_or_anonymous_actor() -> None:
    for kind in ("system", "anonymous"):
        for claims in (_claims(kind=kind), _claims(act={"sub": "worker", "kind": kind})):
            assert authority_from_token(claims) == INVALID_IDENTITY


def test_an_id_at_the_length_limit_is_admitted_in_each_position() -> None:
    at_limit = "x" * MAX_PRINCIPAL_ID_LENGTH
    as_subject = authority_from_token(_claims(sub=at_limit))
    as_actor = authority_from_token(_claims(act={"sub": at_limit}))
    assert isinstance(as_subject, Authority) and as_subject.subject_names == (at_limit,)
    assert isinstance(as_actor, Authority) and as_actor.actor == Principal(at_limit)


def test_an_actor_issuer_equal_to_the_verified_issuer_is_admitted() -> None:
    built = authority_from_token(_claims(act={"sub": "worker", "iss": ISSUER}))
    assert isinstance(built, Authority) and built.actor == Principal("worker")


SCOPE_CASES: dict[str, tuple[dict[str, Any], frozenset[str]]] = {
    "absent": ({}, frozenset()),
    "one": ({"scope": "read"}, frozenset({"read"})),
    "duplicates": ({"scope": "read run read run"}, frozenset({"read", "run"})),
    "case-sensitive": ({"scope": "Read read"}, frozenset({"Read", "read"})),
    "grammar-edges": ({"scope": "!#[]~ files:read"}, frozenset({"!#[]~", "files:read"})),
    "at-the-bound": ({"scope": "a" * MAX_TOKEN_BYTES}, frozenset({"a" * MAX_TOKEN_BYTES})),
}


@pytest.mark.parametrize(("change", "scopes"), SCOPE_CASES.values(), ids=SCOPE_CASES.keys())
def test_only_the_signed_subject_receives_its_scopes(change: dict[str, Any], scopes: frozenset[str]) -> None:
    built = authority_from_token(_claims(**change, act={"sub": "member-7", "scope": "admin", "kind": "user"}))
    assert isinstance(built, Authority)
    (subject,) = built.subjects
    assert subject.scopes == scopes
    # The actor repeats the subject's id and asserts its own scope; it still holds none.
    assert built.actor == Principal("member-7") and built.actor.scopes == frozenset()
    assert built.actor != subject or not scopes


def test_the_token_door_is_named_with_the_doors() -> None:
    assert "authority_from_token" in _DOORS
    with pytest.raises(TypeError, match="authority_from_token"):
        Authority(subjects=frozenset({MEMBER}), actor=MEMBER, provenance="edge")


def test_authority_from_token_adopts_default_actor_for_plain_user() -> None:
    mcp_actor = Principal("service:mcp", kind="service")
    user_auth = authority_from_token(_claims(), default_actor=mcp_actor)
    assert isinstance(user_auth, Authority)
    assert user_auth.subjects == frozenset({MEMBER})
    assert user_auth.actor == mcp_actor
    assert user_auth.provenance == "edge"
    assert user_auth.source_identity == "member-7"


def test_authority_from_token_explicit_act_overrides_default_actor() -> None:
    mcp_actor = Principal("service:mcp", kind="service")
    delegated = authority_from_token(_claims(act={"sub": "worker", "kind": "service"}), default_actor=mcp_actor)
    assert isinstance(delegated, Authority)
    assert delegated.actor == WORKER
    assert delegated.provenance == "edge"


def test_authority_from_token_direct_service_keeps_self_actor() -> None:
    mcp_actor = Principal("service:mcp", kind="service")
    svc_auth = authority_from_token(
        _claims(kind="service", scope="vfs:attest rooms:read"),
        default_actor=mcp_actor,
    )
    assert isinstance(svc_auth, Authority)
    (svc_subject,) = svc_auth.subjects
    assert svc_auth.actor == svc_subject
    assert svc_auth.actor.kind == "service"
    assert svc_auth.actor.scopes == frozenset({"vfs:attest", "rooms:read"})
    assert svc_auth.provenance == "edge"


def test_authority_from_token_none_default_actor_matches_omitted() -> None:
    plain = authority_from_token(_claims(), default_actor=None)
    assert plain == authority_from_token(_claims())


@pytest.mark.parametrize(
    "bad_actor",
    [
        Principal("alice", kind="user"),
        Principal(SYSTEM_NAME, kind="system"),
        Principal(ANONYMOUS_NAME, kind="anonymous"),
        "service:mcp",
    ],
    ids=["user", "system", "anonymous", "bare-str"],
)
def test_authority_from_token_refuses_non_service_default_actor(bad_actor: Any) -> None:
    with pytest.raises(ValueError, match="service"):
        authority_from_token(_claims(), default_actor=bad_actor)


def test_only_a_direct_scoped_service_can_attest_members() -> None:
    """Only an edge-verified direct service bearer holding ``vfs:attest-members`` may attest room members."""
    mcp_actor = Principal("service:mcp", kind="service")
    denied = classified(ErrorKind.permission_denied)

    for default_actor in (None, mcp_actor):
        svc = authority_from_token(
            _claims(sub="room-bridge", kind="service", scope=f"rooms:read {ATTEST_MEMBERS_SCOPE}"),
            default_actor=default_actor,
        )
        assert isinstance(svc, Authority)
        attested = authority_from_attestation(svc, ["alice", "bob"])
        assert isinstance(attested, Authority)
        assert attested.provenance == "attested"
        assert attested.actor == svc.actor
        assert attested.actor.scopes == frozenset({"rooms:read", ATTEST_MEMBERS_SCOPE})
        assert attested.source_identity == "room-bridge"
        assert attested.narrowing == svc.narrowing
        assert attested.subjects == frozenset({Principal("alice"), Principal("bob")})
        assert all(s.kind == "user" and s.scopes == frozenset() for s in attested.subjects)

    # Every ineligible caller receives permission_denied even when members is None, bad, or > MAX_SUBJECTS.
    user_with_scope = authority_from_token(_claims(sub="u1", scope=ATTEST_MEMBERS_SCOPE))
    user_with_default = authority_from_token(_claims(sub="u1", scope=ATTEST_MEMBERS_SCOPE), default_actor=mcp_actor)
    svc_no_scope = authority_from_token(_claims(sub="s1", kind="service"))
    svc_case = authority_from_token(_claims(sub="s1", kind="service", scope="vfs:Attest-Members"))
    svc_suffix = authority_from_token(_claims(sub="s1", kind="service", scope="vfs:attest-members:all"))
    delegated_other = authority_from_token(
        _claims(sub="s1", kind="service", scope=ATTEST_MEMBERS_SCOPE, act={"sub": "proxy", "kind": "service"})
    )
    delegated_self = authority_from_token(
        _claims(sub="s1", kind="service", scope=ATTEST_MEMBERS_SCOPE, act={"sub": "s1", "kind": "service"})
    )
    valid_svc = authority_from_token(_claims(sub="room-bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
    assert isinstance(valid_svc, Authority)
    already_attested = authority_from_attestation(valid_svc, ["alice"])
    assert isinstance(already_attested, Authority)

    ineligible: tuple[Any, ...] = (
        "not-an-authority",
        user_with_scope,
        user_with_default,
        svc_no_scope,
        svc_case,
        svc_suffix,
        delegated_other,
        delegated_self,
        Authority.anonymous(),
        Authority.system(),
        Authority.of(Principal("room-bridge", kind="service", scopes=frozenset({ATTEST_MEMBERS_SCOPE}))),
        already_attested,
    )
    for caller in ineligible:
        for payload in (["alice"], None, ["system"], ["a"] * (MAX_SUBJECTS + 1)):
            assert authority_from_attestation(caller, payload) == denied


def _attest_service() -> Authority:
    svc = authority_from_token(_claims(sub="room-bridge", kind="service", scope=ATTEST_MEMBERS_SCOPE))
    assert isinstance(svc, Authority)
    return svc


@pytest.mark.parametrize(
    "bad_members",
    [
        None,
        [],
        "alice",
        b"alice",
        ("alice",),
        {"alice": True},
        42,
        ["alice", 1],
        [{"sub": "alice"}],
        ["system"],
        ["anon"],
        ["*"],
        ["group:"],
        ["group:eng"],
        ["room-bridge"],
        [""],
        ["   "],
        ["a\x00b"],
        ["a\ud800b"],
        ["a\nb"],
        ["a\tb"],
        ["\u200b"],
        ["ali\u200bce"],
        ["alice "],
        [" alice"],
        ["ali\u00a0ce"],
        ["a\u202eb"],
        ["x" * (MAX_PRINCIPAL_ID_LENGTH + 1)],
    ],
)
def test_authority_from_attestation_rejects_invalid_members(bad_members: object) -> None:
    """Non-list, empty, reserved, self, control, surrogate, and overlong member lists fail atomically."""
    svc = _attest_service()
    invalid = classified(ErrorKind.invalid, detail="invalid attested members")
    assert authority_from_attestation(svc, bad_members) == invalid


def test_authority_from_attestation_redacts_invalid_member_values() -> None:
    """Distinct invalid member strings produce identical refusal payloads with zero reflection."""
    svc = _attest_service()
    assert authority_from_attestation(svc, ["secret-1\x00"]) == authority_from_attestation(svc, ["secret-2\x00"])


def test_authority_from_attestation_preserves_unicode_spelling_at_id_limit() -> None:
    """Valid ids at ``MAX_PRINCIPAL_ID_LENGTH`` and distinct NFC/NFD spellings are preserved verbatim."""
    svc = _attest_service()
    at_limit = "x" * MAX_PRINCIPAL_ID_LENGTH
    nfc = "caf\u00e9"
    nfd = "cafe\u0301"
    built = authority_from_attestation(svc, [at_limit, nfc, nfd, nfc])
    assert isinstance(built, Authority)
    assert built.subject_names == tuple(sorted({at_limit, nfc, nfd}))


def test_authority_from_attestation_deduplicates_order_insensitively() -> None:
    """Permutations and duplicate entries produce equal attested authorities."""
    svc = _attest_service()
    a1 = authority_from_attestation(svc, ["bob", "alice", "alice"])
    a2 = authority_from_attestation(svc, ["alice", "bob"])
    assert a1 == a2


def test_authority_from_attestation_single_member_owns_rows() -> None:
    """A single attested member keeps ``provenance='attested'`` and owns created rows."""
    svc = _attest_service()
    solo = authority_from_attestation(svc, ["alice"])
    assert isinstance(solo, Authority)
    assert solo.provenance == "attested"
    assert solo.owner_subject == "alice"


def test_authority_from_attestation_admits_max_subjects_duplicates() -> None:
    """Exactly ``MAX_SUBJECTS`` duplicate entries are admitted and deduplicated to one subject."""
    svc = _attest_service()
    at_cap = authority_from_attestation(svc, ["alice"] * MAX_SUBJECTS)
    assert isinstance(at_cap, Authority)
    assert at_cap.subject_names == ("alice",)


def test_attested_members_are_bounded_before_deduplication(monkeypatch: pytest.MonkeyPatch) -> None:
    """``MAX_SUBJECTS + 1`` duplicates are refused with ``authority_budget`` before scanning any principal id."""
    svc = _attest_service()
    calls = 0
    real_pid = authority_mod.principal_id

    def spy_pid(raw: object) -> str | None:
        nonlocal calls
        calls += 1
        return real_pid(raw)

    monkeypatch.setattr(authority_mod, "principal_id", spy_pid)
    overflow = authority_from_attestation(svc, ["alice"] * (MAX_SUBJECTS + 1))
    assert overflow == classified(ErrorKind.authority_budget)
    assert calls == 0


# ---------------------------------------------------------------------------
# Lawful principal names
# ---------------------------------------------------------------------------

_REFUSED_RANGES: tuple[tuple[int, int], ...] = (
    (0x0000, 0x001F),
    (0x007F, 0x009F),
    (0xD800, 0xDFFF),
    (0x2028, 0x2029),
    (0x00A0, 0x00A0),
    (0x1680, 0x1680),
    (0x2000, 0x200A),
    (0x202F, 0x202F),
    (0x205F, 0x205F),
    (0x3000, 0x3000),
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFFB),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)


def test_lawful_name_refuses_each_class_at_its_edges() -> None:
    """Every refused range's first and last code point is refused in every position; outside neighbors are admitted."""
    refused_set = {cp for lo, hi in _REFUSED_RANGES for cp in range(lo, hi + 1)}
    for lo, hi in _REFUSED_RANGES:
        for edge in {lo, hi}:
            ch = chr(edge)
            for candidate in (ch, f"{ch}a", f"a{ch}b", f"a{ch}"):
                assert lawful_name(candidate) is False, (hex(edge), repr(candidate))
        for neighbor in (lo - 1, hi + 1):
            if neighbor < 0 or neighbor > 0x10FFFF or neighbor in refused_set:
                continue
            ch = chr(neighbor)
            if neighbor == 0x0020:
                assert lawful_name(f"a{ch}b") is True
                assert lawful_name(f"{ch}a") is False and lawful_name(f"a{ch}") is False
            else:
                for candidate in (ch, f"{ch}a", f"a{ch}b", f"a{ch}"):
                    assert lawful_name(candidate) is True, (hex(neighbor), repr(candidate))


def test_lawful_name_refuses_every_control_surrogate_and_separator() -> None:
    """Every Cc, Cs, Zl, Zp code point and every Zs code point except U+0020 is refused."""
    for cp in range(0x110000):
        cat = unicodedata.category(chr(cp))
        if cat in {"Cc", "Cs", "Zl", "Zp"} or (cat == "Zs" and cp != 0x0020):
            assert lawful_name(f"a{chr(cp)}b") is False, (hex(cp), cat)


def test_lawful_name_bounds_length_and_edge_spaces(monkeypatch: pytest.MonkeyPatch) -> None:
    """Length, edge spaces, non-str values, and str subclasses are checked; a megabyte triggers zero regex scans."""
    assert lawful_name("") is False
    assert lawful_name("a") is True
    assert lawful_name("a" * MAX_PRINCIPAL_ID_LENGTH) is True
    assert lawful_name("a" * (MAX_PRINCIPAL_ID_LENGTH + 1)) is False
    assert lawful_name(" alice") is False
    assert lawful_name("alice ") is False
    assert lawful_name(" ") is False
    assert lawful_name("alice smith") is True
    for non_str in (None, 7, b"alice", ["alice"]):
        assert lawful_name(non_str) is False

    class _SpoofStr(str):
        def __len__(self) -> int:
            return 1

        def __getitem__(self, index: Any) -> str:
            return "a"

    assert lawful_name(_SpoofStr(" alice ")) is False
    assert lawful_name(_SpoofStr("x" * (MAX_PRINCIPAL_ID_LENGTH + 1))) is False
    assert lawful_name(_SpoofStr("alice")) is True

    real_pattern = authority_mod._REFUSED
    calls = 0

    class _SpyPattern:
        def search(self, text: str) -> Any:
            nonlocal calls
            calls += 1
            return real_pattern.search(text)

    monkeypatch.setattr(authority_mod, "_REFUSED", _SpyPattern())
    assert lawful_name("x" * 1_000_000) is False
    assert lawful_name(" " * 1_000_000) is False
    assert lawful_name("") is False
    assert lawful_name(" alice") is False
    assert lawful_name("alice ") is False
    assert calls == 0
    assert lawful_name("alice") is True
    assert calls == 1

    # Oversize and non-str inputs never echo megabytes or raise AttributeError/TypeError.
    with pytest.raises(ValueError, match="1000000-character string"):
        Principal("x" * 1_000_000)
    with pytest.raises(ValueError, match="a int"):
        Principal(7)
    refusal = owner_refusal("x" * 1_000_000)
    assert refusal is not None and "1000000-character string" in refusal and "xxxx" not in refusal
    non_str_refusal = owner_refusal(7)
    assert non_str_refusal is not None and "a int" in non_str_refusal


def test_every_gate_gives_one_verdict_on_a_name() -> None:
    """All five gates agree on every non-reserved string; reserved rules stay gate-specific."""
    samples: tuple[tuple[str, bool], ...] = (
        ("alice", True),
        ("alice smith", True),
        ("a|b", True),
        ("caf\u00e9", True),
        ("\u5c71\u7530\u592a\u90ce", True),
        ("\U0001f600" * MAX_PRINCIPAL_ID_LENGTH, True),
        ("", False),
        ("   ", False),
        (" alice", False),
        ("alice ", False),
        ("a\x00b", False),
        ("a\ud800b", False),
        ("a\nb", False),
        ("a\tb", False),
        ("\u200b", False),
        ("ali\u200bce", False),
        ("ali\u00a0ce", False),
        ("a\u202eb", False),
        ("a\u2028b", False),
        ("x" * (MAX_PRINCIPAL_ID_LENGTH + 1), False),
    )

    def _principal_ok(name: str) -> bool:
        try:
            Principal(name)
        except ValueError:
            return False
        return True

    def _source_id_ok(name: str) -> bool:
        try:
            Authority.of(ALICE, source_identity=name)
        except ValueError:
            return False
        return True

    for name, expected in samples:
        verdicts = (
            lawful_name(name),
            _principal_ok(name),
            principal_id(name) is not None,
            owner_refusal(name) is None,
            _lawful_principal(name),
            _source_id_ok(name),
        )
        assert verdicts == (expected,) * 6, (name, verdicts)

    # Absent values: None is admitted by owner_refusal and source_identity alone.
    assert owner_refusal(None) is None
    assert Authority.of(ALICE, source_identity=None).source_identity is None
    assert _lawful_principal(["alice"]) is False

    # Reserved-name split stays per gate: group:<name> is grantable but never a principal sub or owner.
    assert _lawful_principal("group:eng") is True
    assert _principal_ok("group:eng") is False
    assert principal_id("group:eng") is None
    assert owner_refusal("group:eng") is not None
    for reserved in ("*", "system", "anon"):
        assert _principal_ok(reserved) is False
        assert principal_id(reserved) is None
        assert owner_refusal(reserved) is not None
        assert _lawful_principal(reserved) is False


@pytest.mark.parametrize("bad_kind", ["robot", "", None, "User", 3, []])
def test_a_principal_takes_only_the_four_kinds(bad_kind: Any) -> None:
    """Principal refuses any kind outside user, service, system, and anonymous with ValueError."""
    with pytest.raises(ValueError, match="kind"):
        Principal("carol", kind=bad_kind)


def test_an_authority_refuses_an_unlawful_source_identity() -> None:
    """Authority doors refuse unlawful or non-str source_identity; bare construction still checks the door first."""
    for bad in (
        "",
        "   ",
        " alice",
        "alice ",
        "a\x00b",
        "a\ud800b",
        "a\nb",
        "\u200b",
        "x" * (MAX_PRINCIPAL_ID_LENGTH + 1),
        123,
        True,
        [],
    ):
        with pytest.raises(ValueError, match="source_identity"):
            Authority.of(ALICE, source_identity=bad)  # ty: ignore[invalid-argument-type]
        with pytest.raises(ValueError, match="source_identity"):
            Authority.on_behalf_of({ALICE}, actor=BOT, source_identity=bad)  # ty: ignore[invalid-argument-type]

    # Door token is still checked before shape invariants, source_identity included.
    with pytest.raises(TypeError) as refusal:
        Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge", source_identity="bad\x00")
    assert _names_every_door(refusal)

    assert Authority.of(ALICE, source_identity=None).source_identity is None
    assert Authority.of(ALICE, source_identity="issuer|alice").source_identity == "issuer|alice"
    assert Authority.on_behalf_of({ALICE}, actor=BOT, source_identity="room-bridge").source_identity == "room-bridge"


def test_authority_page_sql_queries_match_refused_ranges() -> None:
    """Both SQL audit fences on authority.md cover the exact 6,308 code points of _REFUSED."""
    page = FsPath(__file__).resolve().parents[1] / "documentation" / "reference" / "python-api" / "authority.md"
    fences = re.findall(r"```sql\n(.*?)```", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    by_engine = {block.splitlines()[0].strip(): block for block in fences if block.splitlines()}
    assert set(by_engine) == {"-- SQLite", "-- Postgres"}
    expected = {cp for cp in range(0x110000) if authority_mod._REFUSED.search(chr(cp)) is not None}
    assert len(expected) == 6_308
    for label, sql in by_engine.items():
        covered: set[int] = set()
        for lo_s, hi_s in re.findall(r"BETWEEN\s+(\d+)\s+AND\s+(\d+)", sql):
            lo, hi = int(lo_s), int(hi_s)
            if (lo, hi) == (1, MAX_PRINCIPAL_ID_LENGTH):
                continue
            covered.update(range(lo, hi + 1))
        for block in re.findall(r"\bIN\s*\(([^)]+)\)", sql, flags=re.DOTALL):
            covered.update(int(n) for n in re.findall(r"\d+", block))
        assert covered == expected, (label, len(covered), len(expected))


def test_str_subclasses_cannot_bypass_reserved_or_safe_formatting() -> None:
    """Hostile str subclasses cannot evade reserved-name checks or inject raw newlines into refusals."""

    class ReservedSpoof(str):
        def __eq__(self, other: object) -> bool:
            return False

        def __hash__(self) -> int:
            return 12345

        def startswith(self, *_args: object, **_kwargs: object) -> bool:
            return False

    class OversizeNewlineSpoof(str):
        def __len__(self) -> int:
            return 5

        def __repr__(self) -> str:
            return "spoofed\nFORGED_LINE"

    for raw in ("*", "system", "anon", "group:eng"):
        spoof = ReservedSpoof(raw)
        with pytest.raises(ValueError):
            Principal(spoof)
        assert principal_id(spoof) is None
        assert owner_refusal(spoof) is not None
        if raw != "group:eng":
            assert _lawful_principal(spoof) is False

    bad_member = OversizeNewlineSpoof("x" * (MAX_PRINCIPAL_ID_LENGTH + 10))
    refusal = membership_refusal("add_member", "group:eng", bad_member, Authority.system())
    assert refusal is not None
    assert "\n" not in refusal.message
    assert "character string" in refusal.message
    assert "FORGED_LINE" not in refusal.message

    spoof_group = ReservedSpoof("group:eng")
    assert membership_refusal("add_member", spoof_group, "alice", Authority.system()) is None
    assert membership_refusal("add_member", ReservedSpoof("not-a-group"), "alice", Authority.system()) is not None


def test_a_name_that_begins_audience_is_no_principal() -> None:
    """Mutant: admit the prefix, and a principal named as an audience is the owner of that audience's sessions."""
    for name in ("audience:1", "audience:", "audience:eng"):
        assert principal_id(name) is None
        assert _lawful_principal(name) is False
    with pytest.raises(ValueError, match="a sub may not start with 'audience:': that names the audience of a session"):
        Principal("audience:1")
    assert principal_id("audiences") == "audiences"


# ---------------------------------------------------------------------------
# The folder of a session
# ---------------------------------------------------------------------------


def test_an_authority_in_a_session_is_equal_only_to_one_in_the_same_folder() -> None:
    ann = Authority.of(Principal("ann"))

    in_s1 = ann.in_session("/tmp/ann/s1")

    assert ann.session_folder is None
    assert in_s1.session_folder == "/tmp/ann/s1"
    assert in_s1 == ann.in_session("/tmp/ann/s1")
    assert hash(in_s1) == hash(ann.in_session("/tmp/ann/s1"))
    assert in_s1 != ann
    assert in_s1 != ann.in_session("/tmp/ann/s2")
    assert (in_s1.subjects, in_s1.actor, in_s1.provenance, in_s1.narrowing) == (
        ann.subjects,
        ann.actor,
        ann.provenance,
        ann.narrowing,
    )
    assert pickle.loads(pickle.dumps(in_s1)) == in_s1
    assert copy.deepcopy(in_s1) == in_s1


@pytest.mark.parametrize(
    "folder",
    ["/tmp", "/tmp/ann", "/tmp/ann/s1/x", "/tmpx/ann/s1", "/tmp/ann/", "/tmp//s1", "/tmp/ann/..", "/docs/a/b", "", 7],
)
def test_in_session_refuses_a_path_that_is_not_a_folder(folder: object) -> None:
    with pytest.raises(ValueError, match="a session's folder is /tmp, its owner's segment and its id"):
        Authority.of(Principal("ann")).in_session(folder)  # ty: ignore[invalid-argument-type]
