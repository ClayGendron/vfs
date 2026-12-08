"""Probe D for the token-verifier spec: the size and shape of key sets that issuers publish today.

For each URL: the HTTP status, the size of the document, and for its keys the count, the key types, the
``alg`` and ``use`` members, whether every key has a ``kid``, and the modulus sizes. The URLs are public
documents; the request carries nothing but a client name. A URL that cannot be reached prints so.
Run with the system interpreter: python3 -I <this file>
"""

from __future__ import annotations

import base64
import json
import urllib.request

URLS = (
    "https://login.microsoftonline.com/common/discovery/v2.0/keys",
    "https://www.googleapis.com/oauth2/v3/certs",
    "https://token.actions.githubusercontent.com/.well-known/jwks",
    "https://gitlab.com/oauth/discovery/keys",
)


def modulus_bits(key: dict[str, object]) -> int:
    n = key.get("n")
    if not isinstance(n, str):
        return 0
    return int.from_bytes(base64.urlsafe_b64decode(n + "=" * (-len(n) % 4)), "big").bit_length()


def main() -> None:
    for url in URLS:
        request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "key-set-probe"})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                status, body = response.status, response.read()
        except OSError as error:
            print(f"{url} -> not reached: {type(error).__name__}")
            continue
        keys = json.loads(body).get("keys", [])
        print(
            f"{url} -> {status}, {len(body):,} bytes, {len(keys)} keys, "
            f"kty {sorted({str(k.get('kty')) for k in keys})}, alg {sorted({str(k.get('alg')) for k in keys})}, "
            f"use {sorted({str(k.get('use')) for k in keys})}, every key has a kid: {all('kid' in k for k in keys)}, "
            f"modulus bits {sorted({modulus_bits(k) for k in keys})}"
        )


if __name__ == "__main__":
    main()
