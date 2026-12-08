"""Probe for study 03: what the shipped verifier and the token door do today.

Five questions, each printed as one line:
  1. A token whose ``iat`` is two seconds ahead of this clock: admitted or refused?
  2. A token signed by a second key of the same issuer (a rotation): admitted or refused?
  3. Claims with ``client_id`` and ``azp`` and no ``act``: who is the actor?
  4. ``act`` as a string, and as an object: what does the door return?
  5. An ``act.sub`` of 300 characters: what does the door return?

Run from the vfs checkout: uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from vfs import authority_from_token
from vfs.authority import Authority
from vfs.mcp import PyJWTVerifier

ISSUER = "https://issuer.example"
AUDIENCE = "https://vfs.example/mcp"


def _key() -> tuple[rsa.RSAPrivateKey, bytes]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private, public


def _mint(private: rsa.RSAPrivateKey, **claims: object) -> str:
    now = int(time.time())
    body = {"iss": ISSUER, "aud": AUDIENCE, "sub": "alice", "exp": now + 300, **claims}
    return jwt.encode(body, private, algorithm="RS256", headers={"kid": "k"})


def _show(result: object) -> str:
    if isinstance(result, Authority):
        subjects = sorted(p.sub for p in result.subjects)
        return f"authority subjects={subjects} actor={result.actor.sub!r} actor_kind={result.actor.kind}"
    return f"{type(result).__name__}: {result}"


async def main() -> None:
    first, first_pem = _key()
    second, _ = _key()
    verifier = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=first_pem)
    now = int(time.time())

    ahead = await verifier.verify_token(_mint(first, iat=now + 2))
    print("1. iat two seconds ahead ->", "admitted" if isinstance(ahead, dict) else _show(ahead))
    on_time = await verifier.verify_token(_mint(first, iat=now))
    print("1. iat on time           ->", "admitted" if isinstance(on_time, dict) else _show(on_time))

    rotated = await verifier.verify_token(_mint(second, iat=now))
    print("2. signed by a second key ->", "admitted" if isinstance(rotated, dict) else _show(rotated))

    base = {"iss": ISSUER, "sub": "alice"}
    print("3. client_id and azp, no act ->", _show(authority_from_token({**base, "client_id": "cursor", "azp": "cursor"})))
    print("4. act as a string  ->", _show(authority_from_token({**base, "act": "agent-7"})))
    print("4. act as an object ->", _show(authority_from_token({**base, "act": {"sub": "agent-7"}})))
    print("5. act.sub of 300 characters ->", _show(authority_from_token({**base, "act": {"sub": "a" * 300}})))


if __name__ == "__main__":
    asyncio.run(main())
