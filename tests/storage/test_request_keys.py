"""The request key's one rule, shared by the router's ingress gate and the storage, and the ``replay`` trait."""

from __future__ import annotations

from vfs.base import AsyncVirtualFileSystem
from vfs.results import ErrorKind
from vfs.storage import TRAIT_VALUES
from vfs.storage.backends.memory import InMemoryStorage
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


async def test_a_keyed_resend_through_another_session_is_not_given_the_first_sessions_answer() -> None:
    """Guards a kept answer crossing sessions: the same people, the same key and the same call, another folder."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    first = await fs.session("s1", principal="ann")
    second = await fs.session("s2", principal="ann")

    made = await first.write(path="/tmp/ann/s1/a.txt", content="one", request_key="k")
    again = await first.write(path="/tmp/ann/s1/a.txt", content="one", request_key="k")
    crossed = await second.write(path="/tmp/ann/s1/a.txt", content="one", request_key="k")
    await fs.close()

    assert made.success and again.success
    assert [str(row.path) for row in again.rows] == ["/tmp/ann/s1/a.txt"]
    assert [error.kind for error in crossed.errors] == [ErrorKind.not_found]
    assert not crossed.rows
