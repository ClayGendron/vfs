"""The rule a request key must keep, the name a keyed call's answer is kept under, and who keeps answers.

A request key is a caller's own name for one call. The file system checks it before any path is
read, and a storage that keeps answers checks it again by the same rule, so the rule lives here,
beneath both. A key is 1 to 255 characters, each from ASCII ``!`` to ``~``, and case is kept::

    request_key_violation("job-42/step-3")  # None
    request_key_violation("")  # "must be 1 to 255 characters, got 0"

A storage keeps one answer for each caller and key, under the request id: the digest of the
caller's owner form and the key. A session's record of a keyed change names the call by the same
id, so the digest and its canonical text live here too::

    request_id_of(
        Authority.of(Principal("ann")), "job-42/step-3"
    )  # 64 hexadecimal characters
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final

from vfs.storage.protocol import SupportsTraits

if TYPE_CHECKING:
    from vfs.authority import Authority

MAX_REQUEST_KEY_LENGTH: Final = 255
"""The most characters a request key holds: the width of an identifier the storage keeps."""

# The lowest and highest character a key may hold, ASCII 0x21 and 0x7E: printable, and no space.
_LOWEST: Final = "!"
_HIGHEST: Final = "~"

# The domain tag of a request id: a change to the owner's canonical form moves it.
_REPLAY_TAG: Final = "vfs.replay.1"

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
# The request id
# ---------------------------------------------------------------------------


def request_id_of(authority: Authority, request_key: str) -> str:
    """The SHA-256 hex of the caller's owner form and *request_key*: the one name a kept answer has.

    The owner is the actor, the sorted subjects and the narrowing, each principal as its ``sub``, its
    kind and its sorted scopes; how the proof of the identity arrived is left out.
    """
    owner = {
        "actor": _principal(authority.actor),
        "subjects": sorted(_principal(subject) for subject in authority.subjects),
        "narrowing": authority.narrowing.value,
    }
    if authority.session_folder is not None:
        owner["session_folder"] = authority.session_folder
    return digest([_REPLAY_TAG, owner, plain(request_key)])


def canonical_json(value: object) -> str:
    """The canonical JSON text of *value*: sorted keys, no spaces, ASCII only, and no float that is not finite."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(value: object) -> str:
    """The SHA-256 hex of *value*'s canonical JSON text, fed one list element or map entry at a time."""
    hasher = hashlib.sha256()
    _feed(hasher, value)
    return hasher.hexdigest()


def plain(value: str) -> str:
    """*value* as an exact ``str``: a string a driver or a caller hands in never reaches a record as its subclass.

    The one spelling of that rule, for a driver's code read by the adapter and for a caller's string an answer echoes.
    """
    return str.__str__(value) if isinstance(value, str) else value


# ---------------------------------------------------------------------------
# The trait
# ---------------------------------------------------------------------------


def keeps_answers(storage: object) -> bool:
    """Whether ``storage`` declares the ``replay`` trait as ``keyed``, and so keeps the answer to a keyed call."""
    return isinstance(storage, SupportsTraits) and storage.traits().get("replay") == "keyed"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _feed(hasher: Any, value: object) -> None:
    """Feed *value*'s canonical text: a list one element at a time, a map one sorted entry at a time."""
    if isinstance(value, list):
        hasher.update(b"[")
        for index, item in enumerate(value):
            hasher.update(b"," if index else b"")
            _feed(hasher, item)
        hasher.update(b"]")
    elif isinstance(value, Mapping):
        hasher.update(b"{")
        for index, key in enumerate(sorted(value)):
            hasher.update(f"{',' if index else ''}{canonical_json(key)}:".encode())
            _feed(hasher, value[key])
        hasher.update(b"}")
    else:
        hasher.update(canonical_json(value).encode())


def _principal(principal: Any) -> list[object]:
    return [plain(principal.sub), principal.kind, sorted(plain(scope) for scope in principal.scopes)]
