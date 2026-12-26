"""A session id: one lawful segment of a vfs path, kept exactly as given, and the id vfs makes when given none."""

from __future__ import annotations

import uuid
from pathlib import PurePosixPath

import pytest

from vfs.exceptions import NotFoundError, ValidationError, VFSError
from vfs.paths import normalize_path
from vfs.results import ErrorKind, classified
from vfs.session_ids import (
    SESSION_ID_MAX_BYTES,
    check_session_id,
    check_turn_id,
    new_session_id,
    new_session_life,
    session_error,
    turn_refusal,
)

LAWFUL = {
    "plain": "conv_123",
    "uuid": "0b0e7c1e-3c55-4b8f-9d0e-2f1a6b9a7c11",
    "colon": "user:42",
    "inner space": "a b",
    "nfc": "café",
    "cjk": "会話",
    "emoji": "\U0001f600",
    "dotfile": ".x",
    "agents name": ".agents",
    "star": "*",
    "quote": "it's",
    "255 ascii": "a" * SESSION_ID_MAX_BYTES,
}

UNLAWFUL = {
    "slash": "user:42/conv:7",
    "empty": "",
    "leading space": " a",
    "trailing space": "a ",
    "newline": "a\nb",
    "nul": "a\x00b",
    "zero width": "a​b",
    "nfd": "café",
    "dot": ".",
    "dotdot": "..",
    "metadata root": ".vfs",
    "256 ascii": "a" * (SESSION_ID_MAX_BYTES + 1),
    "128 e acute": "é" * 128,
}


@pytest.mark.parametrize("value", LAWFUL.values(), ids=LAWFUL.keys())
def test_a_lawful_id_comes_back_unchanged(value: str) -> None:
    assert check_session_id(value) == value


@pytest.mark.parametrize("value", UNLAWFUL.values(), ids=UNLAWFUL.keys())
def test_an_unlawful_id_is_refused(value: str) -> None:
    """Mutant: drop one clause of the rule, and the id it guards comes back unchanged."""
    with pytest.raises(ValidationError) as refused:
        check_session_id(value)
    assert refused.value.result is not None
    [error] = refused.value.result.errors
    assert error.kind is ErrorKind.invalid


@pytest.mark.parametrize(
    "value",
    [" " + "a" * 1_000_000, "a/" * 500_000, "a" * 1_000_000, "\ud800" * 1_000_000, "é" * 128],
    ids=["leading space", "slashes", "plain", "lone surrogates", "two-byte"],
)
def test_an_id_over_the_limit_is_refused_by_its_length_and_never_echoed(value: str) -> None:
    """Mutant: check the length after the other clauses, and a long id is scanned whole and echoed in the message."""
    with pytest.raises(ValidationError, match="at most 255 bytes") as refused:
        check_session_id(value)
    assert value not in str(refused.value)
    assert len(str(refused.value)) < 200


def test_a_refusal_echoes_at_most_the_longest_lawful_id_twice() -> None:
    value = " " + "a" * (SESSION_ID_MAX_BYTES - 1)
    with pytest.raises(ValidationError, match="written as a path keeps it") as refused:
        check_session_id(value)
    assert len(str(refused.value)) < 2 * SESSION_ID_MAX_BYTES + 200


@pytest.mark.parametrize("value", [123, uuid.UUID(int=7), b"conv"], ids=["int", "uuid", "bytes"])
def test_an_id_that_is_no_str_is_a_type_error(value: object) -> None:
    """Mutant: coerce with ``str()``, and ``123`` and ``"123"`` become one session."""
    with pytest.raises(TypeError, match="a session id is a str"):
        check_session_id(value)


@pytest.mark.parametrize("value", LAWFUL.values(), ids=LAWFUL.keys())
def test_an_id_names_its_own_folder(value: str) -> None:
    folder = "/tmp/" + value
    assert check_session_id(value) == value
    assert normalize_path(folder) == folder
    assert PurePosixPath(folder).name == value


def test_a_made_id_is_thirty_lawful_characters() -> None:
    made = {new_session_id() for _ in range(1_000)}
    assert len(made) == 1_000
    for value in made:
        assert len(value) == 30 and value.startswith("ses_")
        assert check_session_id(value) == value


def test_a_life_is_twenty_six_lower_case_characters_and_a_thousand_made_are_a_thousand_different() -> None:
    made = {new_session_life() for _ in range(1_000)}
    assert len(made) == 1_000
    for value in made:
        assert len(value) == 26 and value == value.lower() and value.isalnum() and value.isascii()


def test_a_session_error_is_of_the_class_its_kind_maps_to_and_names_its_op() -> None:
    error = session_error(classified(ErrorKind.not_found, detail="gone"), op="audience")
    assert isinstance(error, NotFoundError)
    assert error.result is not None and error.result.errors[0].kind is ErrorKind.not_found
    assert error.result.ops == ("audience",) and "gone" in str(error)
    assert type(session_error(classified(ErrorKind.unavailable, detail="later"))) is VFSError


# ---------------------------------------------------------------------------
# A turn id
# ---------------------------------------------------------------------------


# One body holds the rule for both ids, so one lawful id and three refused ones show that a turn id reaches it.
@pytest.mark.parametrize("case", ["plain", "256 ascii", "slash", "nul"])
def test_a_turn_id_is_held_to_every_rule_of_a_session_id(case: str) -> None:
    """Mutant: give a turn id a rule of its own, and an id one check takes the other refuses."""
    if case in LAWFUL:
        assert check_turn_id(LAWFUL[case]) == check_session_id(LAWFUL[case]) == LAWFUL[case]
        return
    with pytest.raises(ValidationError) as of_session:
        check_session_id(UNLAWFUL[case])
    with pytest.raises(ValidationError) as of_turn:
        check_turn_id(UNLAWFUL[case])
    assert of_turn.value.result is not None and of_session.value.result is not None
    [turn], [session] = of_turn.value.result.errors, of_session.value.result.errors
    assert turn.kind is ErrorKind.invalid
    assert turn.message == session.message.replace("a session id", "a turn id")
    assert "a session id" not in turn.message


@pytest.mark.parametrize("value", [123, None, uuid.UUID(int=7), b"msg"], ids=["int", "none", "uuid", "bytes"])
def test_a_turn_id_that_is_no_str_raises_type_error(value: object) -> None:
    with pytest.raises(TypeError, match=f"a turn id is a str, got {type(value).__name__}"):
        check_turn_id(value)


def test_a_turn_refusal_says_turn_and_names_its_op() -> None:
    refusal = turn_refusal("a turn id may not be empty")
    assert isinstance(refusal, ValidationError)
    assert refusal.result is not None and refusal.result.ops == ("start_turn",)
    [error] = refusal.result.errors
    assert (error.kind, error.message) == (ErrorKind.invalid, "Invalid: a turn id may not be empty")
    with pytest.raises(ValidationError) as named:
        check_turn_id("a/b", op="rewind")
    assert named.value.result is not None and named.value.result.ops == ("rewind",)
    with pytest.raises(ValidationError) as default:
        check_turn_id("")
    assert default.value.result is not None and default.value.result.ops == ("start_turn",)
