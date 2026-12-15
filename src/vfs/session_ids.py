"""The id of a session and of a turn: the rule both are held to, and the id vfs makes for a session given none.

A session id names one session across the whole file system, and it names the session's folder,
``/tmp/<id>``. So the rule for an id is the path's own rule for one segment, applied without
changing a character. An id is compared byte for byte, and nothing is trimmed, folded or coerced.

```python
check_session_id("conv_123")  # returns "conv_123"
check_session_id("a/b")  # raises ValidationError
check_turn_id("msg_5")  # returns "msg_5": a turn id is held to the same rule
new_session_id()  # "ses_" and 26 characters from 128 random bits
new_session_life()  # 26 characters from 128 random bits, the name of one life of a session's name
```
"""

from __future__ import annotations

import base64
import secrets
from typing import TYPE_CHECKING, Final

from vfs.exceptions import ValidationError, VFSError, exception_for_kind
from vfs.paths import AGENTS_ROOT, MAX_SEGMENT_LENGTH, METADATA_ROOT, normalize_path, validate_segment
from vfs.results import ErrorKind, Outcome, ResultError, classified

if TYPE_CHECKING:
    from collections.abc import Callable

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


def check_session_id(id: object, *, op: str = "session") -> str:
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
    names the rule the id breaks, in an answer whose one op is ``op``. The length is checked first,
    so no later rule reads more than :data:`SESSION_ID_MAX_BYTES` bytes, and a refusal that repeats
    an id is bounded by that length.
    """
    return _checked(id, "a session id", lambda detail: session_refusal(detail, op=op))


def check_turn_id(id: object, *, op: str = "start_turn") -> str:
    """Return ``id`` unchanged when it is a lawful turn id, and raise when it is not.

    A turn id is held to the rule of a session id, whole: one segment of a vfs path, written as a
    path keeps it, of at most :data:`SESSION_ID_MAX_BYTES` bytes in UTF-8. It is kept exactly as
    given and compared by bytes, and it need only differ from the other turns of its session.

    The call raises ``TypeError`` when ``id`` is not a ``str``, and
    :class:`~vfs.exceptions.ValidationError` for any other unlawful id, with one error of the kind
    ``vfs.invalid`` that names the rule broken, in an answer whose one op is ``op``.
    """
    return _checked(id, "a turn id", lambda detail: turn_refusal(detail, op=op))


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


def session_refusal(detail: str, *, op: str = "session") -> ValidationError:
    """Return the error a session refuses with: one ``vfs.invalid`` error, in an answer of ``op``."""
    error = classified(ErrorKind.invalid, detail=detail)
    return ValidationError(error.message, result=Outcome(ops=(op,), errors=[error]))


def turn_refusal(detail: str, *, op: str = "start_turn") -> ValidationError:
    """Return the error a call that names a turn refuses with: one ``vfs.invalid`` error, in an answer of ``op``."""
    error = classified(ErrorKind.invalid, detail=detail)
    return ValidationError(error.message, result=Outcome(ops=(op,), errors=[error]))


def session_error(error: ResultError, *, op: str = "session") -> VFSError:
    """Return the exception a call about a session raises for ``error``, of the class its kind maps to.

    The exception carries an answer whose one error is ``error`` and whose one op is ``op``.
    """
    return exception_for_kind(error.kind)(error.message, result=Outcome(ops=(op,), errors=[error]))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _checked(id: object, what: str, refusal: Callable[[str], ValidationError]) -> str:
    """``id`` when it is one lawful path segment kept as written; *what* names it in the words of a refusal."""
    if not isinstance(id, str):
        msg = f"{what} is a str, got {type(id).__name__}"
        raise TypeError(msg)
    if len(id) > SESSION_ID_MAX_BYTES or len(id.encode("utf-8", "surrogatepass")) > SESSION_ID_MAX_BYTES:
        raise refusal(f"{what} is at most {SESSION_ID_MAX_BYTES} bytes in UTF-8, and this one is longer")
    try:
        validate_segment(id, what)
    except ValueError as exc:
        raise refusal(str(exc)) from None
    kept = normalize_path("/" + id)[1:]
    if kept != id:
        raise refusal(f"{what} must be written as a path keeps it: {id!r} becomes {kept!r}")
    if id in _RESERVED_IDS:
        raise refusal(f"{what} may not be {id!r}, {_RESERVED_IDS[id]}")
    return id
