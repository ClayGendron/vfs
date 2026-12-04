"""Bearer-token verification at the serving edge: one configured key, one proof failure.

A :class:`TokenVerifier` turns a compact bearer token into the claims it
proves, or into the one ``vfs.unauthenticated`` refusal. The shipped
:class:`PyJWTVerifier` checks an RS256 signature with one trusted RSA public
key of at least 2048 bits, given as PEM and parsed once, when the verifier is
made. It makes no network request: a key hint in the token's header (``kid``,
``jku``, ``x5u``) selects nothing, and rotating the key means making a new
verifier. A host with a rotating key set implements the protocol itself.

The token must carry ``iss``, ``exp`` and ``aud``. The issuer is compared as
one exact string, and one issuer serves one principal space: every verifier
in front of the same grants trusts the same issuer, because the signed
``sub`` is stored unchanged. The audience is the resource's own, reserved by
the issuer for access tokens to this resource and never for a client's login;
a token's ``aud`` is that string or an array holding it. Expiry, not-before
and issued-at are checked with no leeway, and each must be a finite number.

A token is admitted for parsing only when it is nonempty ASCII of at most
:data:`vfs.authority.MAX_TOKEN_BYTES` characters, its length read first. Every
failure (a bad signature, a wrong key or algorithm, a wrong issuer or
audience, an expired or malformed token) is the same
``classified(ErrorKind.unauthenticated)``, which carries no path, no claim,
no exception text and no token. Neither success nor failure logs the token.
The type and presence of ``sub`` are left to :func:`vfs.authority_from_token`,
so a signed token and a direct mapping classify a malformed subject alike.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Final, Protocol, runtime_checkable

try:
    import jwt
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
except ImportError as exc:
    msg = "vfs.mcp needs the 'pyjwt[crypto]' package: install vfs-py[mcp]"
    raise ImportError(msg) from exc

from vfs.authority import MAX_TOKEN_BYTES
from vfs.result_errors import ErrorKind, ResultError, classified

if TYPE_CHECKING:
    from collections.abc import Mapping

    from jwt.types import Options

ALGORITHM: Final = "RS256"
"""The one signature algorithm the shipped verifier accepts."""

MIN_RSA_KEY_BITS: Final = 2048
"""The smallest RSA modulus the shipped verifier is configured with."""

# Signature, issuer, audience, expiry, not-before and issued-at are checked; sub and jti are the door's.
_OPTIONS: Final[Options] = {
    "require": ["iss", "exp", "aud"],
    "verify_signature": True,
    "verify_iss": True,
    "verify_aud": True,
    "verify_exp": True,
    "verify_nbf": True,
    "verify_iat": True,
    "verify_sub": False,
    "verify_jti": False,
}
_DATES: Final = ("exp", "nbf", "iat")
# What decoding raises on malformed data: the library's own errors and the parser's.
_DECODE_FAILURES: Final = (jwt.PyJWTError, ValueError, TypeError, OverflowError, RecursionError)


# ---------------------------------------------------------------------------
# The protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class TokenVerifier(Protocol):
    """What turns a bearer token into verified claims, or into the one proof failure."""

    async def verify_token(self, token: str) -> Mapping[str, object] | ResultError:
        """The claims *token* proves, or ``classified(ErrorKind.unauthenticated)`` for any failed proof."""
        ...


# ---------------------------------------------------------------------------
# The shipped verifier
# ---------------------------------------------------------------------------


class PyJWTVerifier:
    """RS256 bearer verification against one configured issuer, audience and RSA public key.

    *issuer* and *audience* are nonblank strings; *public_key* is the PEM of
    an RSA public key of at least 2048 bits. Any other configuration raises
    ``ValueError`` here, before a token is seen.
    """

    __slots__ = ("_audience", "_issuer", "_key")

    def __init__(self, *, issuer: str, audience: str, public_key: bytes) -> None:
        self._issuer = _nonblank("issuer", issuer)
        self._audience = _nonblank("audience", audience)
        self._key = _rsa_public_key(public_key)

    async def verify_token(self, token: str) -> Mapping[str, object] | ResultError:
        """The claims *token* proves, or ``classified(ErrorKind.unauthenticated)``."""
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_BYTES or not token.isascii():
            return _unproven()
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],
                issuer=self._issuer,
                audience=self._audience,
                leeway=0,
                options=_OPTIONS,
            )
        except _DECODE_FAILURES:
            return _unproven()
        if not all(_is_instant(claims[name]) for name in _DATES if name in claims):
            return _unproven()
        return claims


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _unproven() -> ResultError:
    return classified(ErrorKind.unauthenticated)


def _nonblank(setting: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        msg = f"a token verifier needs a nonblank {setting} string"
        raise ValueError(msg)
    return value


def _rsa_public_key(pem: object) -> RSAPublicKey:
    """The parsed key, or ``ValueError`` naming the setting and never the key's bytes."""
    msg = f"a token verifier needs the PEM of an RSA public key of at least {MIN_RSA_KEY_BITS} bits"
    if not isinstance(pem, bytes):
        raise ValueError(msg)
    try:
        key = load_pem_public_key(pem)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise ValueError(msg) from None
    if not isinstance(key, RSAPublicKey) or key.key_size < MIN_RSA_KEY_BITS:
        raise ValueError(msg)
    return key


def _is_instant(value: object) -> bool:
    """A date claim's value is a finite number and never a boolean."""
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
