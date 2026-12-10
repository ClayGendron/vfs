"""The vid: a short opaque value that names one entry at one version of one mount.

A storage mints a vid for every row it reports a version on. Two vids are
equal when, and only when, they name the same entry at the same version of
the same mount, so a caller that read a row can pass its vid back to a
change and the change lands only on that row in that state. A vid is
compared and never taken apart: it is a keyed digest, so it does not give
back the entry or the version, and it grants nothing.

```python
mint = VidMint(mount_identity)
vid = mint.mint(entry_key, version)  # 20 lowercase hex characters
assert is_vid(vid)
```

A caller that requires a path to hold nothing passes :data:`ABSENT`
where it would pass a vid.

The module imports the standard library alone.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Final, Literal

VID_LENGTH: Final = 20
"""How many characters a vid has."""

Vid = Annotated[str, "20 lowercase hex characters that name one entry at one version; compared, never parsed"]
"""Twenty lowercase hex characters that name one entry at one version of one mount."""

ABSENT: Final[Literal["absent"]] = "absent"
"""The mark given where a vid is given: it requires that the path holds no live row.

No vid has this shape, so the two never meet, and it is plain JSON.
"""

VidOrAbsent = Vid | Literal["absent"]
"""What a precondition requires at one path: a vid, or :data:`ABSENT`."""

# The digest is half the vid's length in bytes; ``person`` names this form of the vid.
_DIGEST_BYTES: Final = VID_LENGTH // 2
_PERSON: Final = b"vfs.vid.1"
_HEX: Final[frozenset[str]] = frozenset("0123456789abcdef")
# SQL 32-bit signed integer ceiling; defined here because vid sits below params and storage on the import ladder.
_VERSION_CEILING: Final = 2**31 - 1
_MAX_VERSION_DIGITS: Final = len(str(_VERSION_CEILING))
_VERSION_KEY_MAX_LENGTH: Final = _MAX_VERSION_DIGITS + 1 + VID_LENGTH


# ---------------------------------------------------------------------------
# The shape
# ---------------------------------------------------------------------------


def is_vid(value: object) -> bool:
    """Whether *value* has the shape of a vid: a ``str`` of exactly 20 characters from ``0-9`` and ``a-f``.

    The shape is all that can be known of a vid without its mount: a value
    of this shape that no storage minted passes here and matches no row.
    """
    return isinstance(value, str) and len(value) == VID_LENGTH and _HEX.issuperset(value)


def format_version_key(version: int, vid: Vid) -> str:
    """Format a canonical ``"<version>.<vid>"`` version continuation key."""
    return f"{version}.{vid}"


def parse_version_key(value: object) -> tuple[int, str] | None:
    """Parse a canonical version continuation key ``"<version>.<vid>"``, or return ``None`` if malformed.

    Rejects overlong strings, non-canonical integers (leading zeros, signs,
    zero, values above ``2**31 - 1``) and malformed vids before integer
    conversion.
    """
    if not isinstance(value, str) or len(value) > _VERSION_KEY_MAX_LENGTH:
        return None
    head, dot, tail = value.partition(".")
    if (
        not dot
        or not head
        or len(head) > _MAX_VERSION_DIGITS
        or head[0] == "0"
        or not head.isascii()
        or not head.isdigit()
    ):
        return None
    if not is_vid(tail):
        return None
    version = int(head)
    if version > _VERSION_CEILING:
        return None
    return (version, tail)


def version_key_violation(value: object) -> str | None:
    """Return a refusal message unless *value* is a valid ``"<version>.<vid>"`` continuation key."""
    if parse_version_key(value) is not None:
        return None
    return "must be a version key '<version>.<vid>' from next_versions"


# ---------------------------------------------------------------------------
# The mint
# ---------------------------------------------------------------------------


class VidMint:
    """The vid of each row of one mount, keyed by the mount's identity.

    A storage builds one at first touch from the identity its database was
    provisioned with, so every storage object over one database mints the
    same vid for one row, and a storage over another database mints none of
    its vids. A storage that wants to issue vids may build one over any
    identity that is its own.

    ``mint(entry_key, 0)`` is lawful: no row is at version 0, so the value
    names the entry alone, is on no row and satisfies no precondition.
    """

    __slots__ = ("_key",)

    def __init__(self, mount_identity: str) -> None:
        self._key = mount_identity.encode("ascii")

    def mint(self, entry_key: bytes, version: int) -> Vid:
        """The vid of the entry whose 16 stored id bytes are *entry_key*, at *version*."""
        digest = hashlib.blake2b(
            entry_key + version.to_bytes(8, "big"), digest_size=_DIGEST_BYTES, key=self._key, person=_PERSON
        )
        return digest.hexdigest()
