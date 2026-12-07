"""The rule a request key must keep, and whether a storage keeps the answers to keyed calls.

A request key is a caller's own name for one call. The file system checks it before any path is
read, and a storage that keeps answers checks it again by the same rule, so the rule lives here,
beneath both. A key is 1 to 255 characters, each from ASCII ``!`` to ``~``, and case is kept::

    request_key_violation("job-42/step-3")  # None
    request_key_violation("")  # "must be 1 to 255 characters, got 0"
"""

from __future__ import annotations

from typing import Final

from vfs.storage.protocol import SupportsTraits

MAX_REQUEST_KEY_LENGTH: Final = 255
"""The most characters a request key holds: the width of an identifier the storage keeps."""

# The lowest and highest character a key may hold, ASCII 0x21 and 0x7E: printable, and no space.
_LOWEST: Final = "!"
_HIGHEST: Final = "~"

# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------


def request_key_violation(value: object) -> str | None:
    """Return why ``value`` is not a request key, or ``None`` when it is one.

    The type is checked, then the length, then each character, and the first that fails is the
    answer, so no more than 255 characters are ever read. No answer repeats the key or any part of
    it, because a key may carry what its caller would not print.
    """
    if not isinstance(value, str):
        return f"must be a string, got {type(value).__name__}"
    if not 1 <= len(value) <= MAX_REQUEST_KEY_LENGTH:
        return f"must be 1 to {MAX_REQUEST_KEY_LENGTH} characters, got {len(value)}"
    if not all(_LOWEST <= character <= _HIGHEST for character in value):
        return f"must hold only the ASCII characters {_LOWEST} through {_HIGHEST}"
    return None


# ---------------------------------------------------------------------------
# The trait
# ---------------------------------------------------------------------------


def keeps_answers(storage: object) -> bool:
    """Whether ``storage`` declares the ``replay`` trait as ``keyed``, and so keeps the answer to a keyed call."""
    return isinstance(storage, SupportsTraits) and storage.traits().get("replay") == "keyed"
