"""Two behaviours the verifier declares and no test can see change.

Run from the repository root: ``uv run python agents/2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/probe-review-01-two-verifier-behaviours-no-test-pins.py``.

1. The ``deep-json`` row of ``test_verification_failures_are_indistinguishable`` is longer than
   ``MAX_TOKEN_BYTES``, so the byte budget refuses it and the decoder never sees it. A nested payload of 1,100
   levels fits the budget and reaches ``jwt.decode``; on CPython 3.11, a CI leg, the standard ``json`` module
   raises ``RecursionError`` at that depth, and only the verifier's catch keeps it from escaping. On 3.12 and
   later the same depth parses. Removing ``RecursionError`` from the catch leaves every test green.
2. A token that expired a few seconds ago is refused at zero leeway and admitted at any leeway wider than its age.
   Every expiry and not-before row in the tests sits decades from now, so ``leeway=3600`` also leaves every test
   green. This probe reads the clock only to make the near-expiry token; the tests need not.
"""

import asyncio
import json
import shutil
import subprocess
import sys
import time

sys.path.insert(0, ".")

import jwt

from tests.support.tokens import AUDIENCE, ISSUER, lawful_claims, public_pem, sign, sign_raw, verifier
from vfs.authority import MAX_TOKEN_BYTES
from vfs.result_errors import ErrorKind, classified


def nested(depth: int) -> str:
    base = {"iss": ISSUER, "aud": AUDIENCE, "exp": 4_000_000_000, "sub": "member-7"}
    fields = ",".join(f"{json.dumps(k)}:{json.dumps(v)}" for k, v in base.items())
    return sign_raw("{" + fields + ',"deep":' + "[" * depth + "]" * depth + "}")


async def main() -> None:
    edge = verifier()
    refused = classified(ErrorKind.unauthenticated)

    test_row = nested(100_000)
    print("the test's deep-json token:", len(test_row), "characters; budget", MAX_TOKEN_BYTES)
    print("  over the budget, so refused before decoding:", len(test_row) > MAX_TOKEN_BYTES)

    fits = nested(1_100)
    print("a 1,100-deep token:", len(fits), "characters; within the budget:", len(fits) <= MAX_TOKEN_BYTES)
    print("  the verifier returns the one refusal or the claims here:", type(await edge.verify_token(fits)).__name__)
    for python in ("/usr/bin/python3.11", sys.executable):
        if not shutil.which(python):
            continue
        code = "import json\ntry:\n    json.loads('[' * 1100 + ']' * 1100); print('parses')\nexcept RecursionError: print('RecursionError')"
        out = subprocess.run([python, "-I", "-c", code], capture_output=True, text=True, timeout=30, check=True)
        print(f"  json at 1,100 levels on {python}: {out.stdout.strip()}")

    recent = sign(lawful_claims(exp=int(time.time()) - 5))
    print("a token expired five seconds ago, at the verifier's zero leeway, is refused:", await edge.verify_token(recent) == refused)
    widened = jwt.decode(recent, public_pem(), algorithms=["RS256"], issuer=ISSUER, audience=AUDIENCE, leeway=3600)
    print("the same token at leeway=3600 decodes to claims for:", widened["sub"])


asyncio.run(main())
