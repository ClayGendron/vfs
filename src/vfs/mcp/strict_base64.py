"""Strict RFC 4648 base64: padded, canonical in its padding bits, and bounded before it allocates.

One decoder serves the two MCP halves that take base64 from the wire: a tool argument the forward
half parses, and an inline media block the inverse half reads back.

    >>> decode_strict_base64("QQ==").data
    b'A'
    >>> decode_strict_base64("QR==").error
    'non-canonical base64 padding bits'
"""

from __future__ import annotations

import base64
import re
from typing import Final, Literal, NamedTuple

Alphabet = Literal["standard", "standard_or_urlsafe"]
"""Which alphabets a decode accepts: the standard one alone, or the URL-safe one beside it."""

_STD_B64_RE: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9+/]*={0,2}\Z")
_URLSAFE_B64_RE: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9_-]*={0,2}\Z")


class DecodedBase64(NamedTuple):
    """Outcome of strict RFC 4648 base64 decoding with optional raw byte ceiling."""

    data: bytes | None
    error: str | None
    exceeded_budget: bool


# ---------------------------------------------------------------------------
# Lengths and decoding
# ---------------------------------------------------------------------------


def encoded_length(raw_bytes: int) -> int:
    """The length of the padded base64 encoding of *raw_bytes* bytes."""
    return ((raw_bytes + 2) // 3) * 4


def strict_raw_length(encoded: str, *, alphabet: Alphabet = "standard") -> tuple[int, bool] | None:
    """Return ``(raw_byte_len, is_urlsafe)`` for valid padded base64, or ``None``."""
    if encoded == "":
        return 0, False
    if len(encoded) % 4 != 0 or not encoded.isascii():
        return None
    is_std = _STD_B64_RE.fullmatch(encoded) is not None
    is_url = alphabet == "standard_or_urlsafe" and not is_std and _URLSAFE_B64_RE.fullmatch(encoded) is not None
    if not (is_std or is_url):
        return None
    pad = 2 if encoded.endswith("==") else 1 if encoded.endswith("=") else 0
    return (len(encoded) // 4) * 3 - pad, is_url


def decode_strict_base64(
    encoded: str,
    *,
    alphabet: Alphabet = "standard",
    max_raw_bytes: int | None = None,
    subject: str = "media",
) -> DecodedBase64:
    """Decode strict padded RFC 4648 base64 with canonical padding bits and optional raw byte ceiling.

    When ``max_raw_bytes`` is set, an O(1) encoded-length guard runs before regex or allocation.
    """
    if max_raw_bytes is not None and len(encoded) > encoded_length(max_raw_bytes):
        return DecodedBase64(None, f"encoded {subject} exceeds {max_raw_bytes}-byte limit", True)
    parsed = strict_raw_length(encoded, alphabet=alphabet)
    if parsed is None:
        return DecodedBase64(None, f"invalid {subject} base64 encoding", False)
    raw_len, is_url = parsed
    if raw_len == 0:
        return DecodedBase64(b"", None, False)
    if max_raw_bytes is not None and raw_len > max_raw_bytes:
        return DecodedBase64(None, f"decoded {subject} ({raw_len} bytes) exceeds {max_raw_bytes}-byte limit", True)
    pad = 2 if encoded.endswith("==") else 1 if encoded.endswith("=") else 0
    normalized = encoded.replace("-", "+").replace("_", "/") if is_url else encoded
    decoded = base64.b64decode(normalized.encode("ascii"), validate=True)
    if pad and base64.b64encode(decoded[-(3 - pad) :]).decode("ascii") != normalized[-4:]:
        return DecodedBase64(None, "non-canonical base64 padding bits", False)
    return DecodedBase64(decoded, None, False)
