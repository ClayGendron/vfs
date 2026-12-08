"""Probe A for the token-verifier spec: what PyJWT's own key-set client does, against a loopback server.

Six questions, each printed as one line:
  1. Does ``PyJWKClient`` cap the size of the document it reads?
  2. Does it follow a redirect?
  3. After its five-minute cache has expired, with the endpoint failing: is a key it held still served?
  4. In that state, how many HTTP requests do ten look-ups make?
  5. A set of one key with no ``kid``, and a token with no ``kid``: is the key found?
  6. Which algorithm does ``PyJWK`` bind to an RSA key whose JWK says ``"alg": "PS256"``?

No clock sleep: the library's ``time.monotonic`` is replaced by a counter the probe advances.
Run from the vfs checkout: uv run --no-sync python <this file>
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import jwt
import jwt.api_jwk
import jwt.jwk_set_cache
import jwt.jwks_client
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK: dict[str, Any] = json.loads(RSAAlgorithm.to_jwk(PRIVATE.public_key()))


class Endpoint:
    """What the loopback server answers next, and how many requests it has had."""

    body: bytes = b""
    status: int = 200
    location: str | None = None
    requests: int = 0


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        Endpoint.requests += 1
        self.send_response(Endpoint.status)
        if Endpoint.location is not None:
            self.send_header("Location", Endpoint.location)
        self.send_header("Content-Length", str(len(Endpoint.body)))
        self.end_headers()
        self.wfile.write(Endpoint.body)

    def log_message(self, *args: object) -> None:
        return


class Clock:
    now = 1_000.0


def main() -> None:
    for module in (jwt.api_jwk, jwt.jwk_set_cache, jwt.jwks_client):
        module.time.monotonic = lambda: Clock.now  # type: ignore[attr-defined]
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/jwks.json"

    padded = {"keys": [{**JWK, "kid": "k1"}], "pad": "x" * (5 * 1024 * 1024)}
    Endpoint.body = json.dumps(padded).encode()
    client = jwt.PyJWKClient(url)
    key = client.get_signing_key("k1")
    print(f"1. a document of {len(Endpoint.body):,} bytes -> read whole, key found: {key.key_id}")

    Endpoint.status, Endpoint.location, Endpoint.body = 302, url + "?moved", b""
    try:
        jwt.PyJWKClient(url).get_signing_key("k1")
        print("2. a 302 -> followed")
    except jwt.PyJWKClientError as error:
        print(f"2. a 302 -> not followed: {type(error).__name__}")

    Endpoint.status, Endpoint.location = 200, None
    Endpoint.body = json.dumps({"keys": [{**JWK, "kid": "k1"}]}).encode()
    client = jwt.PyJWKClient(url)
    client.get_signing_key("k1")
    Clock.now += 301
    Endpoint.status, Endpoint.body, Endpoint.requests = 503, b"", 0
    outcomes = []
    for _ in range(10):
        try:
            client.get_signing_key("k1")
            outcomes.append("served")
        except jwt.PyJWKClientError as error:
            outcomes.append(type(error).__name__)
    print(f"3. held key, cache expired, endpoint answers 503 -> {sorted(set(outcomes))}")
    print(f"4. ten look-ups in that state -> {Endpoint.requests} HTTP requests")

    Endpoint.status = 200
    Endpoint.body = json.dumps({"keys": [JWK]}).encode()
    token = jwt.encode({"sub": "a"}, PRIVATE, algorithm="RS256")
    try:
        jwt.PyJWKClient(url).get_signing_key_from_jwt(token)
        print("5. one key with no kid, token with no kid -> found")
    except jwt.PyJWKClientError as error:
        print(f"5. one key with no kid, token with no kid -> {type(error).__name__}: {error}")

    bound = jwt.PyJWK({**JWK, "alg": "PS256"})
    print(f"6. an RSA JWK that says alg PS256 -> PyJWK binds {bound.algorithm_name}")
    server.shutdown()


if __name__ == "__main__":
    main()
