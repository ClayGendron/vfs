"""Canonical ``vfs:///`` URI codec for VFS paths.

Every VFS path maps 1:1 to a ``vfs:///`` URI with an empty authority (matching
RFC 8089's ``file:///`` form) and uppercase RFC 3986 percent-encoding of every
UTF-8 byte outside ``A-Za-z0-9-._~/``::

    vfs_uri("/a b/c#d.png")  # "vfs:///a%20b/c%23d.png"
    path_from_vfs_uri("vfs:///a%20b")  # Path("/a b")

:func:`path_from_vfs_uri` decodes strictly and raises ``ValueError`` on every
malformed or unsafe input: wrong or uppercase scheme, non-empty authority,
query or fragment delimiters, characters outside RFC 3986 ``pchar / "/"``,
malformed percent-escapes, percent-encoded slashes (``%2F`` / ``%2f``), empty
or dot segments (``//``, trailing ``/``, ``.``, ``..``), invalid UTF-8,
leading/trailing segment whitespace, and any path rejected by
:func:`vfs.paths.validate_path`. This module imports no MCP or transport
package and performs no I/O.
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import quote, unquote

from vfs.paths import MAX_PATH_LENGTH, ROOT, Path, validate_path

VFS_URI_SCHEME: Final[str] = "vfs"
"""The lowercase URI scheme naming a canonical VFS path."""

VFS_URI_PREFIX: Final[str] = "vfs:///"
"""The exact scheme, empty authority, and root slash prefix of every canonical VFS URI."""

_MAX_URI_LENGTH: Final[int] = len("vfs://") + 3 * MAX_PATH_LENGTH
"""Upper length guard admitting every valid 1,024-byte UTF-8 path even when fully percent-encoded."""

_RAW_PATH_RE: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9\-._~!$&'()*+,;=:@/%]+\Z")
_PERCENT_ESCAPE_RE: Final[re.Pattern[str]] = re.compile(r"%[0-9A-Fa-f]{2}")
_ENCODED_SLASH_RE: Final[re.Pattern[str]] = re.compile(r"%2[Ff]")


def vfs_uri(path: str | Path) -> str:
    """Encode canonical *path* as a ``vfs:///`` URI using RFC 3986 uppercase percent-encoding.

    Raises ``TypeError`` when *path* is not a ``str`` and ``ValueError`` when
    *path* is rejected by :class:`vfs.paths.Path`. Root ``"/"`` encodes to
    ``"vfs:///"``; unreserved RFC 3986 bytes and ``"/"`` stay literal while all
    other UTF-8 bytes encode with uppercase hexadecimal digits.
    """
    if not isinstance(path, str):
        msg = f"vfs_uri path must be a str, not {type(path).__name__}"
        raise TypeError(msg)
    canonical = Path(path)
    return "vfs://" + quote(str(canonical), safe="/", encoding="utf-8", errors="strict")


def path_from_vfs_uri(uri: str) -> Path:
    """Strictly decode a ``vfs:///`` URI into a branded :class:`vfs.paths.Path`.

    Raises ``TypeError`` when *uri* is not a ``str`` and ``ValueError`` on
    oversized URIs, wrong scheme or non-empty authority, queries or fragments,
    disallowed ASCII or raw non-ASCII characters, malformed percent-escapes,
    ``%2F``/``%2f``, empty or dot segments, invalid UTF-8, segment whitespace
    aliasing, or any kernel :func:`~vfs.paths.validate_path` violation.
    """
    if not isinstance(uri, str):
        msg = f"vfs URI must be a str, not {type(uri).__name__}"
        raise TypeError(msg)
    if len(uri) > _MAX_URI_LENGTH:
        msg = f"vfs URI exceeds maximum length of {_MAX_URI_LENGTH} characters"
        raise ValueError(msg)
    if not uri.startswith(VFS_URI_PREFIX):
        msg = "vfs URI must begin with lowercase 'vfs:///' and an empty authority"
        raise ValueError(msg)
    raw_path = uri[len("vfs://") :]
    if "?" in raw_path or "#" in raw_path:
        msg = "vfs URI must not contain a query or fragment"
        raise ValueError(msg)
    if not _RAW_PATH_RE.match(raw_path):
        msg = "vfs URI path contains characters outside RFC 3986 pchar and '/'"
        raise ValueError(msg)
    if raw_path.count("%") != len(_PERCENT_ESCAPE_RE.findall(raw_path)):
        msg = "vfs URI contains a malformed percent-escape"
        raise ValueError(msg)
    if _ENCODED_SLASH_RE.search(raw_path):
        msg = "vfs URI must not contain percent-encoded slashes (%2F)"
        raise ValueError(msg)
    if raw_path == "/":
        return ROOT
    raw_segments = raw_path[1:].split("/")
    decoded_segments: list[str] = []
    for raw_seg in raw_segments:
        if not raw_seg:
            msg = "vfs URI must not contain empty path segments or a trailing slash"
            raise ValueError(msg)
        try:
            decoded = unquote(raw_seg, encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            msg = "vfs URI contains invalid UTF-8 percent-encoding"
            raise ValueError(msg) from None
        if decoded in {".", ".."}:
            msg = "vfs URI must not contain dot-segments"
            raise ValueError(msg)
        decoded_segments.append(decoded)
    decoded_path = "/" + "/".join(decoded_segments)
    ok, error = validate_path(decoded_path)
    if not ok:
        raise ValueError(error)
    for seg in decoded_segments:
        if seg != seg.strip():
            msg = "vfs URI path segment must not have leading or trailing whitespace"
            raise ValueError(msg)
    return Path(decoded_path)
