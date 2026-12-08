"""Probe F for the token-verifier spec: the prototype of probe B under the rule that a key set is kept five minutes.

What differs from probe B, which stays as the record of the earlier rule:

- A fetched set proves for 300 seconds counted from the start of its fetch, and proves nothing after,
  whether or not a later fetch lands. From 240 seconds a call starts a refresh behind itself.
- A fetch that answers with a key set lands whatever is usable in it, a set with no usable key included,
  and the landed set replaces the held one at once. Only an answer that is no key set is a failed fetch.
- A token with no kid against a set of several keys starts the refresh behind the call as a held key does.
- The fetch runs in a daemon thread of its own and is bounded as a whole by one deadline: the connect,
  the TLS handshake and every read from the connection are given no more than the time left.

Each scenario prints one line. A fetch is counted where it starts. No scenario sleeps.
Run from the vfs checkout: uv run --no-sync python <this file>
"""

from __future__ import annotations

import asyncio
import functools
import http.client
import io
import ipaddress
import json
import socket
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
KEY_SET_REFRESH = 240.0
KEY_SET_REFETCH = 30.0
KEY_SET_FETCH_TIMEOUT = 5.0
KEY_SET_FETCH_DEADLINE = 10.0
MAX_KEY_SET_BYTES = 64 * 1024
USER_AGENT = "python-probe"


class Clock:
    now = 10_000.0


def _monotonic() -> float:
    return Clock.now


class FetchFailed(Exception):
    """A fetch that produced no key set; its one argument is the reason word."""


# ---------------------------------------------------------------------------
# The key set
# ---------------------------------------------------------------------------


class KeySet(NamedTuple):
    by_kid: dict[str, RSAPublicKey]
    usable: int
    only: RSAPublicKey | None

    def pick(self, kid: str | None) -> RSAPublicKey | None:
        return self.only if kid is None else self.by_kid.get(kid)


def parse_key_set(document: object) -> KeySet:
    """The usable keys of a key set, none included; ``FetchFailed`` when the document is no key set."""
    keys = document.get("keys") if isinstance(document, dict) else None
    if not isinstance(keys, list):
        raise FetchFailed("not_json")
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
    return KeySet(by_kid, len(usable), usable[0] if len(usable) == 1 else None)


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
# The blocking fetch, on the standard library, bounded as a whole by one deadline
# ---------------------------------------------------------------------------

TIMEOUTS_GIVEN: list[float] = []


def time_left(deadline: float) -> float:
    """The seconds one socket operation may take: the lesser of the timeout and what is left of the fetch."""
    left = deadline - _monotonic()
    if left <= 0:
        raise FetchFailed("deadline")
    given = min(KEY_SET_FETCH_TIMEOUT, left)
    TIMEOUTS_GIVEN.append(given)
    return given


class _DeadlineReader(io.RawIOBase):
    """The connection's reader: each read is given the time left of the fetch, and none once it has passed."""

    def __init__(self, raw: io.RawIOBase, sock: socket.socket, deadline: float) -> None:
        self._raw, self._sock, self._deadline = raw, sock, deadline

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int | None:
        self._sock.settimeout(time_left(self._deadline))
        return self._raw.readinto(buffer)

    def close(self) -> None:
        if not self.closed:
            self._raw.close()
        super().close()


class _Response(http.client.HTTPResponse):
    def __init__(self, sock: socket.socket, *args: Any, deadline: float, **kwargs: Any) -> None:
        super().__init__(sock, *args, **kwargs)
        self.fp = io.BufferedReader(_DeadlineReader(self.fp.detach(), sock, deadline))  # type: ignore[union-attr]


def _connect(address: tuple[str, int], timeout: object = None, source: object = None, *, deadline: float) -> Any:
    host, port = address
    failure: OSError | None = None
    for family, kind, protocol, _, target in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
        sock = socket.socket(family, kind, protocol)
        try:
            sock.settimeout(time_left(deadline))
            sock.connect(target)
        except OSError as error:
            failure = error
            sock.close()
        except BaseException:
            sock.close()
            raise
        else:
            return sock
    raise failure or OSError("the host has no address")


class _Bounded:
    def __init__(self, *args: Any, deadline: float, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.response_class = functools.partial(_Response, deadline=deadline)
        self._create_connection = functools.partial(_connect, deadline=deadline)


class _Plain(_Bounded, http.client.HTTPConnection):
    pass


class _Secure(_Bounded, http.client.HTTPSConnection):
    pass


class _PlainHandler(urllib.request.HTTPHandler):
    def __init__(self, deadline: float) -> None:
        super().__init__()
        self._deadline = deadline

    def http_open(self, req: Any) -> Any:
        return self.do_open(functools.partial(_Plain, deadline=self._deadline), req)


class _SecureHandler(urllib.request.HTTPSHandler):
    def __init__(self, deadline: float) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(context=self._tls)
        self._deadline = deadline

    def https_open(self, req: Any) -> Any:
        return self.do_open(functools.partial(_Secure, deadline=self._deadline), req, context=self._tls)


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


def fetch_document(url: str, deadline: float) -> bytes:
    """The body at *url*, at most ``MAX_KEY_SET_BYTES`` of it and read before *deadline*, or ``FetchFailed``."""
    handlers: list[Any] = [_NoRedirect(), _PlainHandler(deadline), _SecureHandler(deadline)]
    if is_loopback(urlsplit(url).hostname or ""):
        handlers.append(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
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
            return bytes(body)
    except urllib.error.HTTPError as error:
        error.close()
        raise FetchFailed("status") from None
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise FetchFailed("deadline" if _monotonic() >= deadline else "network") from error


# ---------------------------------------------------------------------------
# The fetched key set: one fetch at a time, shared by every waiter
# ---------------------------------------------------------------------------


class FetchedKeys:
    def __init__(self, url: str, fetch: Any = fetch_document) -> None:
        self.url = url
        self.fetch = fetch
        self.keys: KeySet | None = None
        self.keys_started_at = 0.0
        self.started_at: float | None = None
        self.task: asyncio.Task[None] | None = None
        self.worker: asyncio.Future[KeySet | str] | None = None
        self.starts = 0
        self.failures: list[str] = []
        self.landed: list[int] = []

    def _held(self, now: float) -> KeySet | None:
        if self.keys is None or now - self.keys_started_at >= KEY_SET_LIFETIME:
            return None
        return self.keys

    async def key_for(self, kid: str | None) -> RSAPublicKey | None:
        now = _monotonic()
        held = self._held(now)
        if held is not None:
            key = held.pick(kid)
            if key is not None or (kid is None and held.usable > 1):
                if now - self.keys_started_at >= KEY_SET_REFRESH:
                    self._start(now)
                return key
        task = self._start(now)
        if task is None:
            return None
        await asyncio.shield(task)
        held = self._held(_monotonic())
        return None if held is None else held.pick(kid)

    def _start(self, now: float) -> asyncio.Task[None] | None:
        if self.task is not None and not self.task.done():
            return self.task
        if self.worker is not None and not self.worker.done():
            return None
        if self.started_at is not None and now - self.started_at < KEY_SET_REFETCH:
            return None
        self.started_at = now
        self.starts += 1
        self.task = asyncio.get_running_loop().create_task(self._refresh(now))
        return self.task

    async def _refresh(self, started: float) -> None:
        loop = asyncio.get_running_loop()
        worker: asyncio.Future[KeySet | str] = loop.create_future()
        self.worker = worker

        def hand_back(loaded: KeySet | str) -> None:
            if not worker.done():
                worker.set_result(loaded)

        def run() -> None:
            loaded = self._load(started + KEY_SET_FETCH_DEADLINE)
            try:
                loop.call_soon_threadsafe(hand_back, loaded)
            except RuntimeError:
                return

        threading.Thread(target=run, name="vfs-mcp-key-set", daemon=True).start()
        try:
            loaded = await asyncio.wait_for(asyncio.shield(worker), KEY_SET_FETCH_DEADLINE)
        except TimeoutError:
            loaded = "deadline"
        if isinstance(loaded, str):
            self.failures.append(loaded)
            return
        self.keys, self.keys_started_at = loaded, started
        self.landed.append(loaded.usable)

    def _load(self, deadline: float) -> KeySet | str:
        """Runs in the fetch's own thread and never raises: the key set, or the reason word of the failure."""
        try:
            body = self.fetch(self.url, deadline)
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
        self.document: bytes = b""
        self.publish(*kids)
        self.failure: str | None = None
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def publish(self, *kids: str | None, **extra: Any) -> None:
        self.document = json.dumps({"keys": [jwk_of(kid, **extra) for kid in kids]}).encode()

    def __call__(self, url: str, deadline: float) -> bytes:
        document, failure = self.document, self.failure
        self.entered.set()
        if self.gate is not None:
            self.gate.wait()
        if failure is not None:
            raise FetchFailed(failure)
        return document


def admitted(results: list[Any]) -> int:
    return sum(result is not None for result in results)


async def landed(source: FetchedKeys) -> None:
    if source.task is not None:
        await asyncio.shield(source.task)


async def started(verifier: Verifier, *kids: str | None) -> tuple[Issuer, FetchedKeys, float]:
    """A source whose first fetch has just landed *kids*, and the clock reading at which that fetch started."""
    issuer = Issuer(*kids)
    verifier.source = FetchedKeys("https://issuer.test/jwks.json", issuer)
    verifier.signature_checks = 0
    await verifier.verify_token(sign(kids[0]))
    return issuer, verifier.source, Clock.now


async def every_fifteen_seconds(verifier: Verifier, start: float, kid: str | None, until: int) -> tuple[int, int]:
    """Call with *kid* every 15 seconds; the last second since *start* it was admitted, and the first it was not."""
    last, first_refused = -1, -1
    for second in range(15, until + 1, 15):
        Clock.now = start + second
        if await verifier.verify_token(sign(kid)) is not None:
            last = second
        elif first_refused < 0:
            first_refused = second
        await landed(verifier.source)
    return last, first_refused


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
    Clock.now += 20
    rotated = await asyncio.gather(*(verifier.verify_token(sign("k2")) for _ in range(50)))
    old = await verifier.verify_token(sign("k1"))
    set_started = Clock.now
    print(
        f" 4. 50 tokens of a new kid, 30 s after the fetch started -> fetches {source.starts}, "
        f"{admitted(rotated)} admitted, old kid admitted={old is not None}"
    )

    before, checks = source.starts, verifier.signature_checks
    flood = await asyncio.gather(*(verifier.verify_token(sign(f"x{n}", key="k3")) for n in range(1000)))
    print(
        f" 5. 1,000 tokens, each a different unknown kid, inside the 30 s -> {source.starts - before} fetches, "
        f"{admitted(flood)} admitted, {verifier.signature_checks - checks} signature checks, "
        f"kids held {sorted(source.keys.by_kid) if source.keys else None}"
    )

    Clock.now = set_started + KEY_SET_REFRESH - 1
    before = source.starts
    at_239 = await verifier.verify_token(sign("k1"))
    quiet = source.starts - before
    Clock.now = set_started + KEY_SET_REFRESH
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
        f" 6. a held kid 239 s after its set's fetch started -> admitted={at_239 is not None}, fetches +{quiet}; "
        f"at 240 s -> {answered}, the refresh is in its thread (fetches +{source.starts - before}) "
        f"and a second held kid is admitted meanwhile: {during is not None}"
    )
    issuer.gate.set()
    await landed(source)
    issuer.gate = None

    issuer, source, start = await started(verifier, "k1")
    Clock.now = start + 31
    issuer.gate = threading.Event()
    issuer.entered.clear()
    slow = asyncio.ensure_future(verifier.verify_token(sign("k9", key="k3")))
    await asyncio.to_thread(issuer.entered.wait)
    Clock.now += 9
    issuer.gate.set()
    await slow
    issuer.gate, issuer.failure = None, "status"
    Clock.now = start + 31 + KEY_SET_LIFETIME - 1
    inside = await verifier.verify_token(sign("k1"))
    await landed(source)
    Clock.now = start + 31 + KEY_SET_LIFETIME
    outside = await verifier.verify_token(sign("k1"))
    print(
        f" 7. a fetch that took 9 s to land, then a failing endpoint -> 299 s after that fetch started: "
        f"admitted={inside is not None}; at 300 s: admitted={outside is not None}"
    )

    issuer, source, start = await started(verifier, "k1", "k2")
    Clock.now = start + 1
    issuer.publish("k2")
    last, refused = await every_fifteen_seconds(verifier, start, "k1", 600)
    print(
        f" 8. a key withdrawn 1 s after the fetch, endpoint healthy, a call every 15 s -> last admitted "
        f"{last - 1} s after the withdrawal, refused from {refused - 1} s; fetches {source.starts}, "
        f"failures {source.failures}"
    )

    issuer, source, start = await started(verifier, "k1", "k2")
    issuer.publish("k2")
    Clock.now = start + 50 * 60
    before = source.starts
    crowd = await asyncio.gather(*(verifier.verify_token(sign("k1")) for _ in range(50)))
    kept = await verifier.verify_token(sign("k2"))
    print(
        f" 9. the same on a server with no call for 50 minutes, then 50 tokens of the withdrawn key at once -> "
        f"{admitted(crowd)} admitted, fetches +{source.starts - before}, the published key admitted={kept is not None}"
    )

    issuer, source, start = await started(verifier, "k1", "k2")
    Clock.now = start + 1
    issuer.publish("k2")
    Clock.now = start + KEY_SET_LIFETIME - 1
    edge = await verifier.verify_token(sign("k1"))
    await landed(source)
    after = await verifier.verify_token(sign("k1"))
    print(
        f"10. the same, the first call 298 s after the withdrawal -> admitted={edge is not None}; "
        f"the call after the refresh it started: admitted={after is not None}"
    )

    issuer, source, start = await started(verifier, "k1")
    Clock.now = start + 1
    issuer.publish()
    last, refused = await every_fifteen_seconds(verifier, start, "k1", 600)
    empty_landed, empty_failures = list(source.landed), list(source.failures)
    issuer.publish("k1")
    Clock.now += KEY_SET_REFETCH
    again = await verifier.verify_token(sign("k1"))
    print(
        f"11. the endpoint answers a key set with no key from 1 s on, a call every 15 s -> last admitted at "
        f"{last} s, refused from {refused} s; usable keys of each landed set {empty_landed}, "
        f"failures {empty_failures}; the key published again -> admitted={again is not None}"
    )

    issuer, source, start = await started(verifier, "k1")
    Clock.now = start + 1
    issuer.publish("k1", use="enc")
    last, refused = await every_fifteen_seconds(verifier, start, "k1", 300)
    print(
        f"12. the endpoint answers a key set whose one key is for encryption -> last admitted at {last} s, "
        f"refused from {refused} s; usable keys of each landed set {source.landed}, failures {source.failures}"
    )

    issuer, source, start = await started(verifier, "k1")
    Clock.now = start + 1
    issuer.failure = "status"
    last, refused = await every_fifteen_seconds(verifier, start, "k1", 600)
    failing_starts = source.starts - 1
    issuer.failure = None
    Clock.now += KEY_SET_REFETCH
    back = await verifier.verify_token(sign("k1"))
    print(
        f"13. the endpoint fails from 1 s on for 600 s, a call every 15 s -> last admitted at {last} s, "
        f"refused from {refused} s; fetches in the 600 s: {failing_starts}, failures "
        f"{sorted(set(source.failures))}; the endpoint back -> admitted={back is not None}"
    )

    for word in ("not_json",):
        issuer, source, start = await started(verifier, "k1")
        Clock.now = start + 1
        issuer.document = b'{"keys": "none"}'
        last, refused = await every_fifteen_seconds(verifier, start, "k1", 600)
        print(
            f"14. the endpoint answers JSON that is no key set -> last admitted at {last} s, refused from "
            f"{refused} s; failures {sorted(set(source.failures))} (expected {word})"
        )

    one = Verifier(FetchedKeys("u", Issuer(None)))
    several = Verifier(FetchedKeys("u", Issuer("k1", "k2")))
    alone = await one.verify_token(sign(None))
    Clock.now += 31
    ambiguous = await several.verify_token(sign(None))
    again = await several.verify_token(sign(None))
    print(
        f"15. a token with no kid -> one key: admitted={alone is not None}; two keys: admitted={ambiguous is not None}, "
        f"signature checks {several.signature_checks}, fetches {several.source.starts} after two such tokens"
    )

    issuer, source, start = await started(verifier, None)
    issuer.publish("k1", "k2")
    last, refused = await every_fifteen_seconds(verifier, start, None, 255)
    two_keys = source.keys.usable if source.keys else 0
    issuer.publish(None)
    second = Clock.now
    seen: list[str] = []
    for offset in (10, 30, 200, 225, 240):
        Clock.now = second + offset
        before = source.starts
        result = await verifier.verify_token(sign(None))
        seen.append(f"{offset} s: admitted={result is not None}, fetches +{source.starts - before}")
        await landed(source)
    print(
        f"16. an issuer whose tokens name no kid publishes two keys -> last admitted at {last} s, refused from "
        f"{refused} s with {two_keys} keys held; it goes back to one key -> " + "; ".join(seen)
    )

    wrong = Verifier(FetchedKeys("u", Issuer("k1")))
    hs = jwt.encode({"sub": "a"}, "a-shared-secret-of-thirty-two-bytes", algorithm="HS256", headers={"kid": "zz"})
    refused_hs = await wrong.verify_token(hs)
    print(f"17. an HS256 token with an unknown kid -> admitted={refused_hs is not None}, fetches {wrong.source.starts}")

    hung = Issuer("k1")
    hung.gate = threading.Event()
    slow_source = FetchedKeys("u", hung)
    stuck = Verifier(slow_source)
    global KEY_SET_FETCH_DEADLINE
    KEY_SET_FETCH_DEADLINE = 0.0
    first = await stuck.verify_token(sign("k1"))
    await asyncio.to_thread(hung.entered.wait)
    Clock.now += 31
    second_try = await stuck.verify_token(sign("k1"))
    while_alive = slow_source.starts
    hung.gate.set()
    await asyncio.shield(slow_source.worker)  # type: ignore[arg-type]
    KEY_SET_FETCH_DEADLINE = 10.0
    hung.gate = None
    third = await stuck.verify_token(sign("k1"))
    print(
        f"18. a fetch whose thread outlives the deadline -> waiter admitted={first is not None}; 31 s on, the "
        f"thread still alive, admitted={second_try is not None}, fetches {while_alive}; thread ended -> "
        f"admitted={third is not None}, fetches {slow_source.starts}, failures {slow_source.failures}"
    )

    cancelled = FetchedKeys("u", gated := Issuer("k1"))
    gated.gate = threading.Event()
    waiter = asyncio.ensure_future(Verifier(cancelled).verify_token(sign("k1")))
    await asyncio.to_thread(gated.entered.wait)
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    gated.gate.set()
    await landed(cancelled)
    print(f"19. the one waiter is cancelled mid-fetch -> the fetch still lands: keys held={cancelled.keys is not None}")

    names = FetchedKeys("u", named := Issuer("k1"))
    named.gate = threading.Event()
    held_open = asyncio.ensure_future(Verifier(names).verify_token(sign("k1")))
    await asyncio.to_thread(named.entered.wait)
    fetchers = [thread for thread in threading.enumerate() if thread.name == "vfs-mcp-key-set"]
    print(
        f"20. the fetch's thread -> {len(fetchers)} thread named vfs-mcp-key-set, daemon={fetchers[0].daemon}, "
        f"not the loop's thread: {fetchers[0] is not threading.current_thread()}"
    )
    held_open.cancel()
    await asyncio.gather(held_open, return_exceptions=True)
    print("21. the loop closes with that thread still blocked in its fetch -> see the exit status after the last line")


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
        ("a 200 whose text is not JSON", 200, b"<html>", None, True),
    ]
    for name, status, body, location, declare in cases:
        Endpoint.status, Endpoint.body, Endpoint.location, Endpoint.declare_length = status, body, location, declare
        try:
            fetched = fetch_document(url, _monotonic() + KEY_SET_FETCH_DEADLINE)
            try:
                outcome = f"{len(fetched):,} bytes, {len(parse_key_set(json.loads(fetched)).by_kid)} keys"
            except ValueError:
                outcome = f"{len(fetched):,} bytes returned, which the worker then fails as not_json"
        except FetchFailed as failed:
            outcome = f"FetchFailed({failed})"
        print(f"22. {name} -> {outcome}")
    server.shutdown()
    try:
        fetch_document("http://127.0.0.1:9/jwks.json", _monotonic() + KEY_SET_FETCH_DEADLINE)
    except FetchFailed as failed:
        print(f"23. nothing listening -> FetchFailed({failed})")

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
    print(f"24. a set of eight entries, one usable -> kids kept {sorted(kept.by_kid)}, usable keys {kept.usable}")
    pair = parse_key_set({"keys": [jwk_of("k1"), {**json.loads(RSAAlgorithm.to_jwk(KEYS["k3"])), "kid": "private"}]})
    print(f"25. a fetched set of one public and one private key -> kids kept {sorted(pair.by_kid)}, no failure")


if __name__ == "__main__":
    asyncio.run(scenarios())
    fetches()
    print("26. the last line of the script, printed with a fetch's thread still blocked")
