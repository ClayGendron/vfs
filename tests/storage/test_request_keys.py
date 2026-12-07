"""The request key's one rule, shared by the router's ingress gate and the storage, and the ``replay`` trait."""

from __future__ import annotations

from vfs.storage import TRAIT_VALUES
from vfs.storage.request_keys import MAX_REQUEST_KEY_LENGTH, request_key_violation

# The three texts of the rule, each free of the key it refuses.
_TYPE = "must be a string, got "
_LENGTH = "must be 1 to 255 characters, got "
_ALPHABET = "must hold only the ASCII characters ! through ~"


def test_a_request_key_is_one_to_255_printable_ascii_characters() -> None:
    """Breaks if the alphabet test is widened by one character or the length bound moves by one."""
    accepted = [code for code in range(256) if request_key_violation(chr(code)) is None]
    assert accepted == list(range(0x21, 0x7F))
    assert len(accepted) == 94
    assert MAX_REQUEST_KEY_LENGTH == 255
    for good in ("!" * 255, "~"):
        assert request_key_violation(good) is None
    assert request_key_violation("") == _LENGTH + "0"
    assert request_key_violation("!" * 256) == _LENGTH + "256"
    for bad in ("a b", "k\n", "\x7f", "é"):
        assert request_key_violation(bad) == _ALPHABET
    for value, name in ((b"k", "bytes"), (7, "int"), (True, "bool"), (None, "NoneType")):
        assert request_key_violation(value) == _TYPE + name
    assert TRAIT_VALUES["replay"] == frozenset({"keyed"})
