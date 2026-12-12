"""Bearer-token verification at the serving edge: static key sets, bounded leeway, one proof failure.

A :class:`TokenVerifier` turns a compact bearer token into the claims it
proves, or into the one ``vfs.unauthenticated`` refusal. The shipped
:class:`PyJWTVerifier` checks an RS256 signature against one RSA public key
(``public_key``) or a bounded static key set (``public_keys``: an ordered
sequence of up to :data:`MAX_PUBLIC_KEYS` PEM keys tried in order, or a
``kid``-keyed mapping selecting one exact trusted key fail-closed), each key
at least 2048 bits and parsed once at construction. It makes no network
request: ``jku`` and ``x5u`` headers are always ignored, sequence mode ignores
``kid`` as well, and hosts needing remote JWKS implement :class:`TokenVerifier`
or swap in a new immutable verifier.

The token must carry ``iss``, ``exp`` and ``aud``. The issuer is compared as
one exact string, and one issuer serves one principal space: every verifier
in front of the same grants trusts the same issuer, because the signed
``sub`` is stored unchanged. The audience is the resource's own, reserved by
the issuer for access tokens to this resource and never for a client's login;
a token's ``aud`` is that string or an array holding it. Expiry, not-before
and issued-at are checked with ``leeway`` (default ``0``, configurable up to
:data:`MAX_LEEWAY_SECONDS` seconds as an ``int``, ``float``, or
:class:`datetime.timedelta`), and each must be a finite number.

A token is admitted for parsing only when it is nonempty ASCII of at most
:data:`vfs.authority.MAX_TOKEN_BYTES` characters, its length read first. Every
failure (a bad signature, a wrong key or algorithm, a missing or unknown
``kid`` in mapping mode, a wrong issuer or audience, an expired or malformed
token) is the same ``classified(ErrorKind.unauthenticated)``, which carries no
path, no claim, no exception text and no token. Neither success nor failure
logs the token. The type and presence of ``sub`` are left to
:func:`vfs.authority_from_token`, so a signed token and a direct mapping
classify a malformed subject alike.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import TYPE_CHECKING, Final, Protocol, overload, runtime_checkable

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
    from jwt.types import Options

ALGORITHM: Final = "RS256"
"""The one signature algorithm the shipped verifier accepts."""

MIN_RSA_KEY_BITS: Final = 2048
"""The smallest RSA modulus the shipped verifier is configured with."""

MAX_PUBLIC_KEYS: Final = 8
"""The most RSA public keys one :class:`PyJWTVerifier` holds at once."""

MAX_LEEWAY_SECONDS: Final = 300
"""The largest clock-skew leeway, in seconds, a :class:`PyJWTVerifier` admits."""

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
    """RS256 bearer verification against one configured issuer, audience, RSA key set, and leeway.

    *issuer* and *audience* are nonblank strings. Pass exactly one of
    *public_key* (one RSA public key PEM of at least 2048 bits) or
    *public_keys* (an ordered sequence of 1 to :data:`MAX_PUBLIC_KEYS` PEM
    keys tried in order, or a ``kid``-keyed mapping selecting one exact
    trusted key fail-closed). *leeway* defaults to ``0`` and accepts an
    ``int``, ``float``, or :class:`datetime.timedelta` in ``[0, MAX_LEEWAY_SECONDS]``.
    Every key is parsed once at construction with zero network I/O; any invalid
    configuration raises ``ValueError`` before a token is seen.
    """

    __slots__ = ("_audience", "_issuer", "_keys", "_keys_by_kid", "_leeway")

    @overload
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        public_key: bytes,
        leeway: int | float | timedelta = 0,
    ) -> None: ...

    @overload
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        public_keys: Sequence[bytes] | Mapping[str, bytes],
        leeway: int | float | timedelta = 0,
    ) -> None: ...

    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        public_key: bytes | None = None,
        public_keys: Sequence[bytes] | Mapping[str, bytes] | None = None,
        leeway: int | float | timedelta = 0,
    ) -> None:
        self._issuer = _nonblank("issuer", issuer)
        self._audience = _nonblank("audience", audience)
        self._leeway = _checked_leeway(leeway)
        if (public_key is None) == (public_keys is None):
            msg = "a token verifier needs exactly one of public_key or public_keys"
            raise ValueError(msg)
        if public_key is not None:
            self._keys: tuple[RSAPublicKey, ...] = (_rsa_public_key(public_key),)
            self._keys_by_kid: dict[str, RSAPublicKey] | None = None
        else:
            self._keys, self._keys_by_kid = _parsed_key_set(public_keys)

    async def verify_token(self, token: str) -> Mapping[str, object] | ResultError:
        """The claims *token* proves, or ``classified(ErrorKind.unauthenticated)``."""
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_BYTES or not token.isascii():
            return _unproven()
        if self._keys_by_kid is not None:
            claims = self._decode_by_kid(token, self._keys_by_kid)
        else:
            claims = self._decode_sequence(token)
        if claims is None or not all(_is_instant(claims[name]) for name in _DATES if name in claims):
            return _unproven()
        return claims

    def _decode_by_kid(self, token: str, keys_by_kid: dict[str, RSAPublicKey]) -> dict[str, object] | None:
        try:
            header = jwt.get_unverified_header(token)
        except _DECODE_FAILURES:
            return None
        kid = header.get("kid")
        if not isinstance(kid, str) or (key := keys_by_kid.get(kid)) is None:
            return None
        try:
            return jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                issuer=self._issuer,
                audience=self._audience,
                leeway=self._leeway,
                options=_OPTIONS,
            )
        except _DECODE_FAILURES:
            return None

    def _decode_sequence(self, token: str) -> dict[str, object] | None:
        for key in self._keys:
            try:
                return jwt.decode(
                    token,
                    key,
                    algorithms=[ALGORITHM],
                    issuer=self._issuer,
                    audience=self._audience,
                    leeway=self._leeway,
                    options=_OPTIONS,
                )
            except jwt.InvalidSignatureError:
                continue
            except _DECODE_FAILURES:
                return None
        return None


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


def _checked_leeway(leeway: object) -> float:
    """*leeway* normalized to a finite ``float`` in ``[0, MAX_LEEWAY_SECONDS]``, or ``ValueError``."""
    msg = f"a token verifier needs a finite leeway between 0 and {MAX_LEEWAY_SECONDS} seconds"
    if isinstance(leeway, bool):
        raise ValueError(msg)
    if isinstance(leeway, timedelta):
        seconds = leeway.total_seconds()
    elif isinstance(leeway, int):
        if leeway < 0 or leeway > MAX_LEEWAY_SECONDS:
            raise ValueError(msg)
        seconds = float(leeway)
    elif isinstance(leeway, float):
        seconds = leeway
    else:
        raise ValueError(msg)
    if not math.isfinite(seconds) or seconds < 0 or seconds > MAX_LEEWAY_SECONDS:
        raise ValueError(msg)
    return 0.0 if seconds == 0 else seconds


def _parsed_key_set(public_keys: object) -> tuple[tuple[RSAPublicKey, ...], dict[str, RSAPublicKey] | None]:
    """Validate and parse a bounded sequence or ``kid`` mapping of PEM keys."""
    if isinstance(public_keys, Mapping):
        if not 1 <= len(public_keys) <= MAX_PUBLIC_KEYS:
            msg = f"a token verifier needs between 1 and {MAX_PUBLIC_KEYS} public_keys"
            raise ValueError(msg)
        by_kid: dict[str, RSAPublicKey] = {}
        for kid, pem in public_keys.items():
            by_kid[_nonblank("kid", kid)] = _rsa_public_key(pem)
        return (), by_kid
    if isinstance(public_keys, Sequence) and not isinstance(public_keys, (bytes, bytearray, memoryview, str)):
        if not 1 <= len(public_keys) <= MAX_PUBLIC_KEYS:
            msg = f"a token verifier needs between 1 and {MAX_PUBLIC_KEYS} public_keys"
            raise ValueError(msg)
        unique: list[RSAPublicKey] = []
        for pem in public_keys:
            parsed = _rsa_public_key(pem)
            if parsed not in unique:
                unique.append(parsed)
        return tuple(unique), None
    msg = "a token verifier needs public_keys as a sequence or kid mapping of PEM bytes"
    raise ValueError(msg)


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
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)
