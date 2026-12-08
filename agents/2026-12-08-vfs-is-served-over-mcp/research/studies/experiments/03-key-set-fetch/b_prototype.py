"""Probe B for the token-verifier spec: a prototype of the fetched key set, driven with no clock sleep.

The prototype is the smallest thing that shows the decided behaviour can be built on the standard library
and PyJWT: one blocking fetch in a worker thread, one task per fetch that every waiter shares, a fake clock
the probe advances, and a fetch function the probe replaces. It is a probe, not the code to land.

Each scenario prints one line. A fetch is counted where it starts.
Run from the vfs checkout: uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import ssl
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt.algorithms import RSAAlgorithm

ISSUER = "https://issuer.test"
AUDIENCE = "https://vfs.test/mcp"
ALGORITHM = "RS256"
MIN_RSA_KEY_BITS = 2048
KEY_SET_LIFETIME = 300.0
KEY_SET_REFETCH_INTERVAL = 30.0
KEY_SET_MAX_AGE = 3600.0
KEY_SET_FETCH_TIMEOUT = 5.0
KEY_SET_FETCH_DEADLINE = 10.0
MAX_KEY_SET_BYTES = 64 * 1024


class Clock:
    now = 10_000.0


def _monotonic() -> float:
    return Clock.now


class FetchFailed(Exception):
    """A fetch that produced no usable key set; its one argument is the reason word."""


# ---------------------------------------------------------------------------
# The key set
# ---------------------------------------------------------------------------


class KeySet(NamedTuple):
    by_kid: dict[str, RSAPublicKey]
    only: RSAPublicKey | None

    def pick(self, kid: str | None) -> RSAPublicKey | None:
        return self.only if kid is None else self.by_kid.get(kid)


def parse_key_set(document: object) -> KeySet:
    keys = document.get("keys") if isinstance(document, dict) else None
    if not isinstance(keys, list):
        raise FetchFailed("no_usable_key")
    by_kid: dict[str, RSAPublicKey] = {}
    usable: list[RSAPublicKey] = []
    for jwk in keys:
        key = _usable_rsa_key(jwk)
        if key is None:
            continue
        usable.append(key)
        kid = jwk.get("kid")
        if isinstance(kid, str):
            by_kid.setdefault(kid, key)
    if not usable:
        raise FetchFailed("no_usable_key")
    return KeySet(by_kid, usable[0] if len(usable) == 1 else None)


def _usable_rsa_key(jwk: object) -> RSAPublicKey | None:
    if not isinstance(jwk, dict) or jwk.get("kty") != "RSA" or "d" in jwk:
        return None
    if jwk.get("use", "sig") != "sig" or jwk.get("alg", ALGORITHM) != ALGORITHM:
        return None
    if "kid" in jwk and not isinstance(jwk["kid"], str):
        return None
    if "key_ops" in jwk and not (isinstance(jwk["key_ops"], list) and "verify" in jwk["key_ops"]):
        return None
    try:
        key = RSAAlgorithm.from_jwk(jwk)
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
    return key if isinstance(key, RSAPublicKey) and key.key_size >= MIN_RSA_KEY_BITS else None


# ---------------------------------------------------------------------------
# The blocking fetch, on the standard library
# ---------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def fetch_document(url: str) -> bytes:
    """The body at *url*, at most ``MAX_KEY_SET_BYTES`` of it, or ``FetchFailed`` with a reason word."""
    handlers: list[Any] = [_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context())]
    if is_loopback(urlsplit(url).hostname or ""):
        handlers.append(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "vfs-py"})
    deadline = _monotonic() + KEY_SET_FETCH_DEADLINE
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=KEY_SET_FETCH_TIMEOUT) as response:
            if response.status != 200:
                raise FetchFailed("status")
            declared = response.headers.get("Content-Length")
            if declared is not None and declared.isdigit() and int(declared) > MAX_KEY_SET_BYTES:
                raise FetchFailed("too_large")
            body = bytearray()
            while piece := response.read1(8192):
                body += piece
                if len(body) > MAX_KEY_SET_BYTES:
                    raise FetchFailed("too_large")
                if _monotonic() > deadline:
                    raise FetchFailed("deadline")
            return bytes(body)
    except urllib.error.HTTPError as error:
        error.close()
        raise FetchFailed("status") from None
    except (OSError, ValueError) as error:
        raise FetchFailed("network") from error


# ---------------------------------------------------------------------------
# The fetched key set: one fetch at a time, shared by every waiter
# ---------------------------------------------------------------------------


class FetchedKeys:
    def __init__(self, url: str, fetch: Any = fetch_document) -> None:
        self.url = url
        self.fetch = fetch
        self.keys: KeySet | None = None
        self.fetched_at: float | None = None
        self.attempted_at: float | None = None
        self.task: asyncio.Task[None] | None = None
        self.thread: asyncio.Future[KeySet | str] | None = None
        self.starts = 0
        self.failures: list[str] = []

    def _held(self, now: float) -> KeySet | None:
        if self.keys is None or self.fetched_at is None or now - self.fetched_at >= KEY_SET_MAX_AGE:
            return None
        return self.keys

    async def key_for(self, kid: str | None) -> RSAPublicKey | None:
        now = _monotonic()
        held = self._held(now)
        if held is not None:
            key = held.pick(kid)
            if key is not None:
                if self.fetched_at is not None and now - self.fetched_at >= KEY_SET_LIFETIME:
                    self._start(now)
                return key
            if kid is None:
                return None
        task = self._start(now)
        if task is None:
            return None
        await asyncio.shield(task)
        held = self._held(_monotonic())
        return None if held is None else held.pick(kid)

    def _start(self, now: float) -> asyncio.Task[None] | None:
        if self.task is not None and not self.task.done():
            return self.task
        if self.thread is not None and not self.thread.done():
            return None
        if self.attempted_at is not None and now - self.attempted_at < KEY_SET_REFETCH_INTERVAL:
            return None
        self.attempted_at = now
        self.starts += 1
        self.task = asyncio.get_running_loop().create_task(self._refresh())
        return self.task

    async def _refresh(self) -> None:
        self.thread = asyncio.get_running_loop().run_in_executor(None, self._load)
        try:
            loaded = await asyncio.wait_for(asyncio.shield(self.thread), KEY_SET_FETCH_DEADLINE)
        except TimeoutError:
            loaded = "deadline"
        if isinstance(loaded, str):
            self.failures.append(loaded)
            return
        self.keys, self.fetched_at = loaded, _monotonic()

    def _load(self) -> KeySet | str:
        """Runs in a worker thread and never raises: the key set, or the reason word of the failure."""
        try:
            body = self.fetch(self.url)
            try:
                document = json.loads(body)
            except (ValueError, RecursionError):
                return "not_json"
            return parse_key_set(document)
        except FetchFailed as failed:
            return str(failed)


class Verifier:
    def __init__(self, source: FetchedKeys, leeway: float = 60) -> None:
        self.source = source
        self.leeway = leeway
        self.signature_checks = 0

    async def verify_token(self, token: str) -> dict[str, Any] | None:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            return None
        kid = header.get("kid")
        if header.get("alg") != ALGORITHM or (kid is not None and not isinstance(kid, str)):
            return None
        key = await self.source.key_for(kid)
        if key is None:
            return None
        self.signature_checks += 1
        try:
            return jwt.decode(
                token, key, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=self.leeway
            )
        except jwt.PyJWTError:
            return None


# ---------------------------------------------------------------------------
# The scenarios
# ---------------------------------------------------------------------------

KEYS = {kid: rsa.generate_private_key(public_exponent=65537, key_size=2048) for kid in ("k1", "k2", "k3")}


def jwk_of(kid: str | None, **extra: Any) -> dict[str, Any]:
    source = KEYS[kid or "k1"]
    jwk = json.loads(RSAAlgorithm.to_jwk(source.public_key()))
    return {**jwk, **({"kid": kid} if kid else {}), **extra}


def sign(kid: str | None, key: str = "", alg: str = ALGORITHM, **claims: Any) -> str:
    body = {"iss": ISSUER, "aud": AUDIENCE, "sub": "member-7", "exp": 4_000_000_000, **claims}
    headers = {"kid": kid} if kid is not None else None
    return jwt.encode(body, KEYS[key or kid or "k1"], algorithm=alg, headers=headers)


class Issuer:
    """The patched fetch: the document served next, or the failure raised, and a gate a fetch can block on."""

    def __init__(self, *kids: str | None) -> None:
        self.document: bytes = json.dumps({"keys": [jwk_of(kid) for kid in kids]}).encode()
        self.failure: str | None = None
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def publish(self, *kids: str | None) -> None:
        self.document = json.dumps({"keys": [jwk_of(kid) for kid in kids]}).encode()

    def __call__(self, url: str) -> bytes:
        self.entered.set()
        if self.gate is not None:
            self.gate.wait()
        if self.failure is not None:
            raise FetchFailed(self.failure)
        return self.document


def admitted(results: list[Any]) -> int:
    return sum(result is not None for result in results)


async def scenarios() -> None:
    issuer = Issuer("k1")
    source = FetchedKeys("https://issuer.test/jwks.json", issuer)
    verifier = Verifier(source)

    together = await asyncio.gather(*(verifier.verify_token(sign("k1")) for _ in range(50)))
    print(f" 1. 50 tokens at once, nothing held -> {source.starts} fetch, {admitted(together)} admitted")

    coroutine = verifier.verify_token(sign("k1"))
    try:
        coroutine.send(None)
        print(" 2. a held key -> the call yielded to the loop")
    except StopIteration as done:
        print(f" 2. a held key -> answered with no await, admitted={done.value is not None}, fetches {source.starts}")

    Clock.now += 10
    early = await verifier.verify_token(sign("k2"))
    print(f" 3. unknown kid 10 s after a fetch -> admitted={early is not None}, fetches {source.starts}")

    issuer.publish("k1", "k2")
    Clock.now += 21
    rotated = await asyncio.gather(*(verifier.verify_token(sign("k2")) for _ in range(50)))
    old = await verifier.verify_token(sign("k1"))
    print(
        f" 4. 50 tokens of a new kid, 31 s after the fetch -> fetches {source.starts}, "
        f"{admitted(rotated)} admitted, old kid admitted={old is not None}"
    )

    before, checks = source.starts, verifier.signature_checks
    flood = await asyncio.gather(*(verifier.verify_token(sign(f"x{n}", key="k3")) for n in range(1000)))
    print(
        f" 5. 1,000 tokens, each a different unknown kid, inside the 30 s -> {source.starts - before} fetches, "
        f"{admitted(flood)} admitted, {verifier.signature_checks - checks} signature checks, "
        f"kids held {sorted(source.keys.by_kid) if source.keys else None}"
    )

    Clock.now += KEY_SET_LIFETIME
    before = source.starts
    issuer.gate = threading.Event()
    issuer.entered.clear()
    coroutine = verifier.verify_token(sign("k1"))
    try:
        coroutine.send(None)
        answered = "yielded"
    except StopIteration as done:
        answered = f"answered with no await, admitted={done.value is not None}"
    await asyncio.to_thread(issuer.entered.wait)
    during = await verifier.verify_token(sign("k2"))
    print(
        f" 6. five minutes on, a held kid -> {answered}; the refresh is in its thread "
        f"(fetches +{source.starts - before}) and a second held kid is admitted meanwhile: {during is not None}"
    )
    issuer.gate.set()
    await asyncio.shield(source.task)  # type: ignore[arg-type]
    issuer.gate = None

    issuer.failure = "status"
    before = source.starts
    served = 0
    for _ in range(20):
        Clock.now += 15
        served += (await verifier.verify_token(sign("k1"))) is not None
        await asyncio.gather(*(verifier.verify_token(sign("k3")) for _ in range(5)))
        if source.task is not None:
            await asyncio.shield(source.task)
    print(
        f" 7. the endpoint fails for 300 s, a call every 15 s -> held kid admitted {served} of 20, "
        f"unknown kid never, fetches {source.starts - before}, failures {sorted(set(source.failures))}"
    )

    Clock.now = (source.fetched_at or 0) + KEY_SET_MAX_AGE
    late = await verifier.verify_token(sign("k1"))
    print(f" 8. an hour after the last good fetch, still failing -> held kid admitted={late is not None}")

    issuer.failure = None
    Clock.now += 30
    back = await verifier.verify_token(sign("k1"))
    print(f" 9. the endpoint is back -> admitted={back is not None}")

    one = Verifier(FetchedKeys("u", Issuer(None)))
    several = Verifier(FetchedKeys("u", Issuer("k1", "k2")))
    alone = await one.verify_token(sign(None))
    Clock.now += 31
    ambiguous = await several.verify_token(sign(None))
    again = await several.verify_token(sign(None))
    print(
        f"10. a token with no kid -> one key: admitted={alone is not None}; two keys: admitted={ambiguous is not None}, "
        f"signature checks {several.signature_checks}, fetches {several.source.starts} after two such tokens"
    )

    wrong = Verifier(FetchedKeys("u", Issuer("k1")))
    hs = jwt.encode({"sub": "a"}, "a-shared-secret-of-thirty-two-bytes", algorithm="HS256", headers={"kid": "zz"})
    refused = await wrong.verify_token(hs)
    print(f"11. an HS256 token with an unknown kid -> admitted={refused is not None}, fetches {wrong.source.starts}")

    hung = Issuer("k1")
    hung.gate = threading.Event()
    slow = FetchedKeys("u", hung)
    stuck = Verifier(slow)
    global KEY_SET_FETCH_DEADLINE
    KEY_SET_FETCH_DEADLINE = 0.0
    first = await stuck.verify_token(sign("k1"))
    await asyncio.to_thread(hung.entered.wait)
    Clock.now += 31
    second = await stuck.verify_token(sign("k1"))
    while_alive = slow.starts
    hung.gate.set()
    await asyncio.shield(slow.thread)  # type: ignore[arg-type]
    KEY_SET_FETCH_DEADLINE = 10.0
    hung.gate = None
    third = await stuck.verify_token(sign("k1"))
    print(
        f"12. a fetch that outlives its deadline -> waiter admitted={first is not None}; 31 s on, its thread still "
        f"alive, admitted={second is not None}, fetches {while_alive}; thread ended -> admitted={third is not None}, "
        f"fetches {slow.starts}, failures {slow.failures}"
    )

    cancelled = FetchedKeys("u", gated := Issuer("k1"))
    gated.gate = threading.Event()
    waiter = asyncio.ensure_future(Verifier(cancelled).verify_token(sign("k1")))
    await asyncio.to_thread(gated.entered.wait)
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    gated.gate.set()
    await asyncio.shield(cancelled.task)  # type: ignore[arg-type]
    print(f"13. the one waiter is cancelled mid-fetch -> the fetch still lands: keys held={cancelled.keys is not None}")


# ---------------------------------------------------------------------------
# The blocking fetch against a loopback server
# ---------------------------------------------------------------------------


class Endpoint:
    status = 200
    body = b""
    location: str | None = None
    declare_length = True


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(Endpoint.status)
        if Endpoint.location is not None:
            self.send_header("Location", Endpoint.location)
        if Endpoint.declare_length:
            self.send_header("Content-Length", str(len(Endpoint.body)))
        self.end_headers()
        self.wfile.write(Endpoint.body)

    def log_message(self, *args: object) -> None:
        return


def fetches() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/jwks.json"
    good = json.dumps({"keys": [jwk_of("k1"), jwk_of("k2")]}).encode()
    cases: list[tuple[str, int, bytes, str | None, bool]] = [
        ("a 200 with two keys", 200, good, None, True),
        ("a 404", 404, b"{}", None, True),
        ("a 302 to another path", 302, b"", url + "?moved", True),
        ("a body one byte over the cap, length declared", 200, b" " * (MAX_KEY_SET_BYTES + 1), None, True),
        ("a body one byte over the cap, no length declared", 200, b" " * (MAX_KEY_SET_BYTES + 1), None, False),
        ("a body exactly at the cap", 200, good + b" " * (MAX_KEY_SET_BYTES - len(good)), None, True),
    ]
    for name, status, body, location, declare in cases:
        Endpoint.status, Endpoint.body, Endpoint.location, Endpoint.declare_length = status, body, location, declare
        try:
            fetched = fetch_document(url)
            outcome = f"{len(fetched):,} bytes, {len(parse_key_set(json.loads(fetched)).by_kid)} keys"
        except FetchFailed as failed:
            outcome = f"FetchFailed({failed})"
        print(f"14. {name} -> {outcome}")
    server.shutdown()
    try:
        fetch_document("http://127.0.0.1:9/jwks.json")
    except FetchFailed as failed:
        print(f"15. nothing listening -> FetchFailed({failed})")

    filtered = {
        "keys": [
            jwk_of("k1"),
            jwk_of("k2", alg="PS256"),
            jwk_of("k3", use="enc"),
            {"kty": "EC", "kid": "ec", "crv": "P-256", "x": "AA", "y": "AA"},
            {"kty": "oct", "kid": "hs", "k": "c2VjcmV0"},
            {**json.loads(RSAAlgorithm.to_jwk(KEYS["k3"])), "kid": "private"},
            {**json.loads(RSAAlgorithm.to_jwk(rsa.generate_private_key(65537, 1024).public_key())), "kid": "small"},
            "not-a-key",
        ]
    }
    kept = parse_key_set(filtered)
    print(f"16. a set of eight entries, one usable -> kids kept {sorted(kept.by_kid)}, sole key set: {kept.only is not None}")


if __name__ == "__main__":
    asyncio.run(scenarios())
    fetches()
