"""A turn's values, and the one text a session's shell state is stored as."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime

import pytest

from vfs.paths import MAX_PATH_LENGTH
from vfs.turns import (
    NO_TURN,
    TURNS_PAGE_DEFAULT,
    ShellState,
    Turn,
    TurnPage,
    decode_shell_state,
    encode_shell_state,
)

ENV_BYTES = 32_768
CEILING = 7 * ENV_BYTES + 2 * MAX_PATH_LENGTH + 19


def test_a_turn_and_a_page_are_frozen_values() -> None:
    turn = Turn("msg_5", 2, datetime(2026, 12, 15, tzinfo=UTC))
    page = TurnPage((turn,), "2")
    assert (turn.id, turn.number, page.rows, page.next_after) == ("msg_5", 2, (turn,), "2")
    assert turn == Turn("msg_5", 2, datetime(2026, 12, 15, tzinfo=UTC))
    with pytest.raises(dataclasses.FrozenInstanceError):
        turn.number = 3  # ty: ignore[invalid-assignment]
    with pytest.raises(dataclasses.FrozenInstanceError):
        page.next_after = None  # ty: ignore[invalid-assignment]
    assert (NO_TURN, TURNS_PAGE_DEFAULT) == (0, 100)


def test_a_shell_state_is_encoded_with_sorted_keys_and_decodes_to_itself() -> None:
    state = ShellState("/notes", (("HOME", "/"), ("LC_ALL", "C.UTF-8"), ("PATH", "/usr/bin:/bin"), ("TZ", "UTC")))

    text = encode_shell_state(state)

    assert text == '{"cwd":"/notes","env":{"HOME":"/","LC_ALL":"C.UTF-8","PATH":"/usr/bin:/bin","TZ":"UTC"}}'
    assert decode_shell_state(text) == state
    wide = ShellState("/café/会話", (("K", "naïve \U0001f600"),))
    assert encode_shell_state(wide) == '{"cwd":"/café/会話","env":{"K":"naïve \U0001f600"}}'
    assert decode_shell_state(encode_shell_state(wide)) == wide
    assert decode_shell_state(encode_shell_state(ShellState("/", ()))) == ShellState("/", ())


def test_two_equal_states_are_one_text() -> None:
    one = ShellState("/notes", (("A", "1"), ("B", "2")))
    other = ShellState("/notes", (("B", "2"), ("A", "1")))
    assert encode_shell_state(one) == encode_shell_state(other)
    assert decode_shell_state(encode_shell_state(other)) == one


def test_a_state_with_a_control_character_holds_no_nul_as_stored() -> None:
    state = ShellState("/", (("K", "a\x00b\x01\n\x7f"),))
    text = encode_shell_state(state)
    assert "\x00" not in text and "\n" not in text
    assert "\\u0000" in text
    assert decode_shell_state(text) == state


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        "{}",
        '{"cwd":"/"}',
        '{"env":{}}',
        '{"cwd":7,"env":{}}',
        '{"cwd":"/","env":[]}',
        '{"cwd":"/","env":{"K":1}}',
        '{"cwd":"/","env":{},"more":1}',
    ],
)
def test_a_text_that_is_no_state_does_not_decode(text: str) -> None:
    with pytest.raises(ValueError, match="no stored shell state"):
        decode_shell_state(text)


@pytest.mark.parametrize(
    "state",
    [
        ShellState("/", (("K", "\x01" * (ENV_BYTES - 1)),)),
        ShellState("/", tuple((f"{n:x}", "") for n in range(3_392))),
        ShellState("/" + '"' * (MAX_PATH_LENGTH - 1), ()),
        ShellState(
            "/" + "\\" * (MAX_PATH_LENGTH - 1), tuple((chr(65 + n % 26) * (n // 26 + 1), "") for n in range(200))
        ),
    ],
    ids=["control characters", "shortest names", "quoted directory", "both"],
)
def test_a_stored_state_is_at_most_its_ceiling_in_bytes(state: ShellState) -> None:
    counted = sum(len(name.encode()) + len(value.encode()) for name, value in state.env)
    assert counted <= ENV_BYTES and len(state.cwd.encode()) <= MAX_PATH_LENGTH
    stored = encode_shell_state(state).encode()
    assert len(stored) <= CEILING == 231_443
    assert len(stored) <= 7 * counted + 2 * len(state.cwd.encode()) + 19
    assert json.loads(stored) == {"cwd": state.cwd, "env": dict(state.env)}


def test_a_stored_text_nested_past_what_the_parser_takes_is_no_state() -> None:
    """Guards a ``RecursionError`` raised out of a line for a text only a direct write to the store could hold."""
    with pytest.raises(ValueError, match="no stored shell state"):
        decode_shell_state("[" * 100_000)
