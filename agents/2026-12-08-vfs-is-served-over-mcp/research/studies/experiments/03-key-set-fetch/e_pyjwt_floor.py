"""Probe E for the token-verifier spec: the PyJWT calls the spec relies on, at the declared floor and as installed.

Run twice, once per version:
  uv run --no-project --with 'pyjwt[crypto]==2.10.1' python <this file>     (the floor of the ``mcp`` extra)
  uv run --no-sync python <this file>                                       (from the vfs checkout: as installed)
Each run prints the version, the type ``RSAAlgorithm.from_jwk`` returns, the header ``get_unverified_header``
reads, the subject of a token proved against an audience collection with a leeway, and what the library does
with a token whose header lists a critical extension nothing understands.
"""

from __future__ import annotations

import json

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

OPTIONS = {"require": ["iss", "exp", "aud"], "verify_sub": False, "verify_jti": False}


def main() -> None:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = RSAAlgorithm.from_jwk(json.loads(RSAAlgorithm.to_jwk(private.public_key())))
    claims = {"iss": "i", "aud": "a", "exp": 4_000_000_000, "sub": "s"}
    token = jwt.encode(claims, private, algorithm="RS256", headers={"kid": "k1"})
    print(jwt.__version__, type(public).__name__, jwt.get_unverified_header(token))
    proved = jwt.decode(token, public, algorithms=["RS256"], issuer="i", audience=["x", "a"], leeway=60, options=OPTIONS)
    print(proved["sub"])
    critical = jwt.encode({"sub": "s"}, private, algorithm="RS256", headers={"crit": ["zz"], "zz": 1})
    try:
        jwt.decode(critical, public, algorithms=["RS256"])
        print("unknown crit: admitted")
    except jwt.PyJWTError as error:
        print("unknown crit:", type(error).__name__)


if __name__ == "__main__":
    main()
