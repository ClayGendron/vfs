"""Probe C for the token-verifier spec: the leeway PyJWT applies, and what one proof costs on this machine.

  1. With ``leeway=60``: is a token issued two seconds ahead admitted, one that expired 30 seconds ago, one that
     expired 90 seconds ago, one not valid for another 30 and another 90 seconds?
  2. With ``leeway=0``: the same five.
  3. What do the header read, the whole proof and the import of one JWK cost, as a median over many runs?
  4. How large is a parsed key set of seven RSA keys in memory?

The times of question 3 are a measurement of one machine for the Cost section, not a test.
Run from the vfs checkout: uv run --no-sync python <this file>
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

ISSUER = "https://issuer.test"
AUDIENCE = "https://vfs.test/mcp"
PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC = PRIVATE.public_key()


def sign(**claims: Any) -> str:
    body = {"iss": ISSUER, "aud": AUDIENCE, "sub": "member-7", **claims}
    return jwt.encode(body, PRIVATE, algorithm="RS256", headers={"kid": "k1"})


def admitted(token: str, leeway: float) -> bool:
    try:
        jwt.decode(token, PUBLIC, algorithms=["RS256"], issuer=ISSUER, audience=AUDIENCE, leeway=leeway)
    except jwt.PyJWTError:
        return False
    return True


def median_microseconds(call: Any, runs: int = 2000) -> float:
    samples = []
    for _ in range(runs):
        started = time.perf_counter_ns()
        call()
        samples.append(time.perf_counter_ns() - started)
    return statistics.median(samples) / 1000


def main() -> None:
    now = int(time.time())
    cases = {
        "iat 2 s ahead": {"exp": now + 300, "iat": now + 2},
        "exp 30 s ago": {"exp": now - 30},
        "exp 90 s ago": {"exp": now - 90},
        "nbf 30 s ahead": {"exp": now + 300, "nbf": now + 30},
        "nbf 90 s ahead": {"exp": now + 300, "nbf": now + 90},
    }
    for number, leeway in ((1, 60), (2, 0)):
        answers = ", ".join(
            f"{name}: {'admitted' if admitted(sign(**claims), leeway) else 'refused'}" for name, claims in cases.items()
        )
        print(f"{number}. leeway={leeway} -> {answers}")

    token = sign(exp=now + 300, iat=now, scope="files", client_id="5f1b6c0e-6d0f-4a40-9f0f-0d8f6e0c7a11")
    jwk = json.loads(RSAAlgorithm.to_jwk(PUBLIC))
    print(
        f"3. a token of {len(token)} characters -> header read {median_microseconds(lambda: jwt.get_unverified_header(token)):.0f} us, "
        f"whole proof {median_microseconds(lambda: admitted(token, 60)):.0f} us, "
        f"import of one RSA JWK {median_microseconds(lambda: RSAAlgorithm.from_jwk(jwk), 500):.0f} us (medians)"
    )
    seven = {f"k{n}": RSAAlgorithm.from_jwk(jwk) for n in range(7)}
    document = json.dumps({"keys": [{**jwk, "kid": kid} for kid in seven]})
    print(
        f"4. seven keys -> a document of {len(document):,} bytes; the dict of seven parsed keys is "
        f"{sys.getsizeof(seven)} bytes plus seven key objects of {sys.getsizeof(PUBLIC)} bytes each on the Python side"
    )


if __name__ == "__main__":
    main()
