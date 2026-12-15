"""The id of a session: the rule that makes it one lawful folder name, and the id vfs makes when given none.

A session id names one session across the whole file system, and it names the session's folder,
``/tmp/<id>``. So the rule for an id is the path's own rule for one segment, applied without
changing a character. An id is compared byte for byte, and nothing is trimmed, folded or coerced.

```python
check_session_id("conv_123")  # returns "conv_123"
check_session_id("a/b")  # raises ValidationError
new_session_id()  # "ses_" and 26 characters from 128 random bits
new_session_life()  # 26 characters from 128 random bits, the name of one life of a session's name
```
"""

from __future__ import annotations

import base64
import secrets
from typing import Final

from vfs.exceptions import ValidationError, VFSError, exception_for_kind
from vfs.paths import AGENTS_ROOT, MAX_SEGMENT_LENGTH, METADATA_ROOT, normalize_path, validate_segment
from vfs.results import ErrorKind, Outcome, ResultError, classified

SESSION_ID_MAX_BYTES: Final = MAX_SEGMENT_LENGTH
"""The longest session id, in UTF-8 bytes, which is the longest segment of a path."""

# A storage mounted at /tmp reads /tmp/.vfs and /tmp/.agents as its own reserved roots.
_RESERVED_IDS: Final[dict[str, str]] = {
    METADATA_ROOT.lstrip("/"): "the name of a mount's reserved tree",
    AGENTS_ROOT.lstrip("/"): "the name of a mount's tools and skills",
}
_MADE_ID_PREFIX: Final = "ses_"
_MADE_ID_BYTES: Final = 16


# ---------------------------------------------------------------------------
# Checking and making an id
# ---------------------------------------------------------------------------


def check_session_id(id: object) -> str:
    """Return ``id`` unchanged when it is a lawful session id, and raise when it is not.

    A lawful id is one segment of a vfs path, written as a path keeps it, of at most
    :data:`SESSION_ID_MAX_BYTES` bytes in UTF-8. It is not empty or blank. It holds no ``/``, NUL,
    control character or lone surrogate, and none of the format and bidi characters a path refuses.
    It is not ``.``, ``..``, ``.vfs`` or ``.agents``. It is in NFC and has no space at either end,
    because an id that normalisation would change is refused rather than changed. So the folder
    ``/tmp/<id>`` is exactly the folder of that id.

    The call raises ``TypeError`` when ``id`` is not a ``str``, since coercing ``123`` would make it
    the same session as ``"123"``. It raises :class:`~vfs.exceptions.ValidationError` for any other
    unlawful id. The error carries an answer whose one error is of the kind ``vfs.invalid`` and
    names the rule the id breaks. The length is checked first, so no later rule reads more than
    :data:`SESSION_ID_MAX_BYTES` bytes, and a refusal that repeats an id is bounded by that length.
    """
    if not isinstance(id, str):
        msg = f"a session id is a str, got {type(id).__name__}"
        raise TypeError(msg)
    if len(id) > SESSION_ID_MAX_BYTES or len(id.encode("utf-8", "surrogatepass")) > SESSION_ID_MAX_BYTES:
        raise session_refusal(f"a session id is at most {SESSION_ID_MAX_BYTES} bytes in UTF-8, and this one is longer")
    try:
        validate_segment(id, "a session id")
    except ValueError as exc:
        raise session_refusal(str(exc)) from None
    kept = normalize_path("/" + id)[1:]
    if kept != id:
        raise session_refusal(f"a session id must be written as a path keeps it: {id!r} becomes {kept!r}")
    if id in _RESERVED_IDS:
        raise session_refusal(f"a session id may not be {id!r}, {_RESERVED_IDS[id]}")
    return id


def new_session_id() -> str:
    """Return a new session id, ``ses_`` and 26 lower-case characters from 128 random bits.

    The bits come from the operating system's secure generator. So no caller can guess an id vfs
    makes, and two processes that make ids at the same moment do not make the same one. The prefix
    reserves nothing, and a host may pass an id of its own that begins ``ses_``.
    """
    encoded = base64.b32encode(secrets.token_bytes(_MADE_ID_BYTES)).decode("ascii")
    return _MADE_ID_PREFIX + encoded.rstrip("=").lower()


def new_session_life() -> str:
    """Return a new life, 26 lower-case characters from 128 random bits, with no prefix.

    A life names one making of a session's name. A name that is removed and made again is another
    session with another life, so a row filed under a life on a mount passes to no later session.
    The bits come from the operating system's secure generator, as an id's do.
    """
    encoded = base64.b32encode(secrets.token_bytes(_MADE_ID_BYTES)).decode("ascii")
    return encoded.rstrip("=").lower()


def session_refusal(detail: str) -> ValidationError:
    """Return the error a session refuses with, a ``ValidationError`` that carries one ``vfs.invalid`` error."""
    error = classified(ErrorKind.invalid, detail=detail)
    return ValidationError(error.message, result=Outcome(ops=("session",), errors=[error]))


def session_error(error: ResultError, *, op: str = "session") -> VFSError:
    """Return the exception a call about a session raises for ``error``, of the class its kind maps to.

    The exception carries an answer whose one error is ``error`` and whose one op is ``op``.
    """
    return exception_for_kind(error.kind)(error.message, result=Outcome(ops=(op,), errors=[error]))
