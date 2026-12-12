"""Signed bearer tokens for tests: one RSA key pair per process, a verifier for it, and the claims of a lawful token.

The dates sit far from any clock a test could run under, so expiry and not-before are decided by the claims
alone: ``LIVE`` is in the year 2096, ``PAST`` in 1970.
"""

from __future__ import annotations

from functools import cache
from typing import Any, Final

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.api_jws import PyJWS

from vfs.mcp import PyJWTVerifier

ISSUER: Final = "https://issuer.test"
AUDIENCE: Final = "https://vfs.test/mcp"
LIVE: Final = 4_000_000_000
PAST: Final = 1_000
SUBJECT: Final = "member-7"
ALGORITHM: Final = "RS256"


@cache
def private_key() -> rsa.RSAPrivateKey:
    """The process's one signing key, made once: a 2048-bit RSA key costs tens of milliseconds to make."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@cache
def other_private_key() -> rsa.RSAPrivateKey:
    """A second key, whose signatures the verifier must refuse."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@cache
def third_private_key() -> rsa.RSAPrivateKey:
    """A third key, untrusted in two-key rotation tests."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def public_pem(key: rsa.RSAPrivateKey | None = None) -> bytes:
    """The PEM of *key*'s public half, the process key by default."""
    chosen = private_key() if key is None else key
    return chosen.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def verifier() -> PyJWTVerifier:
    """A verifier configured for the process key, the test issuer and the test audience."""
    return PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=public_pem())


def lawful_claims(**changes: Any) -> dict[str, Any]:
    """The claims of a lawful token for ``member-7``, with *changes* applied; a value of ``None`` removes a claim."""
    claims: dict[str, Any] = {"iss": ISSUER, "aud": AUDIENCE, "exp": LIVE, "sub": SUBJECT}
    for name, value in changes.items():
        if value is None:
            claims.pop(name, None)
        else:
            claims[name] = value
    return claims


def sign(claims: dict[str, Any], *, key: rsa.RSAPrivateKey | None = None, headers: dict[str, Any] | None = None) -> str:
    """*claims* signed with RS256 under *key*, the process key by default."""
    return jwt.encode(claims, private_key() if key is None else key, algorithm=ALGORITHM, headers=headers)


def sign_raw(payload: str, *, algorithm: str = ALGORITHM) -> str:
    """*payload*, JSON text written by hand, signed as it stands: the shapes ``jwt.encode`` refuses to write."""
    return PyJWS().encode(payload.encode(), private_key(), algorithm=algorithm)
