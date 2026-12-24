"""A prototype of a credential that shows nothing of itself, and of a header sent to one origin and no other.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_13_a_credential_that_shows_nothing_and_a_header_sent_to_one_origin.py

Written for part 13. Nothing in `src/` holds a credential for a server, so the probe holds a sketch of the type
and of the carrier and runs each against the HTTP library the MCP SDK uses. The sketches are not the build.
"""

from __future__ import annotations

import asyncio
import copy
import hmac
import importlib.metadata
import inspect
import json
import pickle
import traceback
from typing import Any

import httpx2
from mcp.client import streamable_http
from mcp.shared import _httpx_utils

from vfs import Authority
from vfs.authority import MAX_TOKEN_BYTES, Principal
from vfs.result_errors import ErrorKind, ResultError

SECRET = "s3cr3t-T0KEN-9f2c"
_SECRETS: dict[int, str] = {}


class Credential:
    """A sketch: the secret is kept out of the instance, so nothing that walks the object finds it."""

    __slots__ = ("__weakref__",)

    def __new__(cls, *args: Any, **kwargs: Any) -> Credential:
        raise TypeError("a credential is made by Credential.bearer")

    @classmethod
    def bearer(cls, token: str) -> Credential:
        if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_BYTES:
            raise ValueError("a bearer token is a nonempty string within the token bound")
        if not token.isascii() or any(ch <= " " or ch == "\x7f" for ch in token):
            raise ValueError("a bearer token holds no blank and no control character")
        made = object.__new__(cls)
        _SECRETS[id(made)] = token
        return made

    def write_header(self, headers: Any) -> None:
        headers["Authorization"] = "Bearer " + _SECRETS[id(self)]

    def found_in(self, data: str | bytes) -> bool:
        secret = _SECRETS[id(self)]
        return (secret.encode() in data) if isinstance(data, bytes) else (secret in data)

    def same_as(self, other: Credential) -> bool:
        return hmac.compare_digest(_SECRETS[id(self)], _SECRETS[id(other)])

    def __repr__(self) -> str:
        return "Credential(bearer=<hidden>)"

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce_ex__(self, protocol: Any) -> Any:
        raise TypeError("a credential is not pickled")

    def __copy__(self) -> Credential:
        return self

    def __deepcopy__(self, memo: Any) -> Credential:
        return self


def origin_of(url: httpx2.URL) -> tuple[str, str, int | None]:
    port = url.port or {"http": 80, "https": 443}.get(url.scheme)
    return (url.scheme, url.host.lower(), port)


class Carrier(httpx2.Auth):
    """A sketch: the header is written only on a request to the one origin, and any other request is stopped."""

    def __init__(self, endpoint: str, credential: Credential) -> None:
        self._origin = origin_of(httpx2.URL(endpoint))
        self._credential = credential

    def auth_flow(self, request: httpx2.Request) -> Any:
        if origin_of(request.url) != self._origin or request.url.userinfo:
            raise httpx2.RequestError("the request left the registered origin", request=request)
        self._credential.write_header(request.headers)
        yield request


def shows(label: str, text: str) -> None:
    print(f"  {label}: {text!r}; holds the secret {SECRET in text}")


def the_credential() -> None:
    print("a credential:")
    cred = Credential.bearer(SECRET)
    shows("repr", repr(cred))
    shows("str", str(cred))
    shows("f-string", f"{cred} {cred!r} {cred:>40}")
    shows(
        "vars and slots",
        f"{getattr(cred, '__dict__', None)} {[getattr(cred, s, None) for s in cred.__slots__ if s != '__weakref__']}",
    )
    shows("dir", " ".join(name for name in dir(cred) if not name.startswith("__")))
    for label, act in (("pickle", lambda: pickle.dumps(cred)), ("json", lambda: json.dumps({"c": cred}))):
        try:
            act()
            print(f"  {label}: succeeded")
        except Exception as error:
            shows(label, f"{type(error).__name__}: {error}")
    print(f"  copy and deepcopy return the same object: {copy.copy(cred) is cred and copy.deepcopy(cred) is cred}")
    print(
        f"  equal to another of the same token: {cred == Credential.bearer(SECRET)}; same_as: {cred.same_as(Credential.bearer(SECRET))}"
    )
    print(f"  found_in a text and in bytes: {cred.found_in('x ' + SECRET)} {cred.found_in(SECRET.encode())}")
    try:
        Credential()
    except TypeError as error:
        print(f"  the bare constructor: TypeError: {error}")
    for bad in ("", "two words", "line\nbreak", "café", "x" * (MAX_TOKEN_BYTES + 1), 7):
        try:
            Credential.bearer(bad)  # type: ignore[arg-type]
            print("  a bad token was accepted")
        except ValueError as error:
            shown = repr(bad)[:24]
            print(
                f"  bearer({shown}): ValueError; the message repeats the input {str(bad) in str(error) if bad else False}"
            )
    try:
        ResultError(kind=ErrorKind.unavailable, message="x", data={"credential": cred}).model_dump_json()
        print("  an error holding one was written as JSON")
    except Exception as error:
        shows("an error holding one, written as JSON", f"{type(error).__name__}: {str(error)[:90]}")

    def fails(credential: Credential) -> None:
        raise RuntimeError("after the credential was made")

    try:
        fails(cred)
    except RuntimeError as error:
        frames = traceback.TracebackException.from_exception(error, capture_locals=True)
        shows("a traceback printed with its locals", "".join(frames.format())[-160:])


async def the_carrier() -> None:
    print("\na header sent to one origin:")
    seen: list[tuple[str, bool]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append((str(request.url), "authorization" in request.headers))
        return httpx2.Response(200, json={})

    for endpoint, tries in (
        (
            "https://maps.example/mcp",
            (
                "https://maps.example/mcp",
                "https://MAPS.example/mcp",
                "https://maps.example:443/mcp",
                "https://maps.example:8443/mcp",
                "https://maps.example./mcp",
                "http://maps.example/mcp",
                "https://user:pw@maps.example/mcp",
                "https://other.example/mcp",
            ),
        ),
        (
            "http://127.0.0.1:8000/mcp",
            (
                "http://127.0.0.1:8000/mcp",
                "https://127.0.0.1:8000/mcp",
                "http://localhost:8000/mcp",
                "http://[::1]:8000/mcp",
            ),
        ),
    ):
        carrier = Carrier(endpoint, Credential.bearer(SECRET))
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer), auth=carrier, trust_env=False) as client:
            print(f"  registered {endpoint}")
            for url in tries:
                seen.clear()
                try:
                    await client.post(url, json={})
                    print(f"    {url}: sent, with the header {seen[0][1]}")
                except httpx2.RequestError as error:
                    print(f"    {url}: stopped before a byte ({len(seen)} requests reached the transport): {error}")


async def a_redirect() -> None:
    print("\na redirect, sent by the SDK's own helper with the carrier on the client:")
    for endpoint, target in (
        ("https://maps.example/mcp", "https://maps.example/mcp/"),
        ("https://maps.example/mcp", "https://other.example/mcp"),
        ("http://127.0.0.1/mcp", "https://127.0.0.1/mcp"),
        ("http://127.0.0.1:8000/mcp", "http://localhost:8000/mcp"),
    ):
        seen: list[tuple[str, bool]] = []

        def answer(
            request: httpx2.Request, target: str = target, seen: list[tuple[str, bool]] = seen
        ) -> httpx2.Response:
            seen.append((str(request.url), "authorization" in request.headers))
            if len(seen) == 1:
                return httpx2.Response(307, headers={"location": target})
            return httpx2.Response(200, json={})

        carrier = Carrier(endpoint, Credential.bearer(SECRET))
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer), auth=carrier, trust_env=False) as client:
            try:
                response = await _httpx_utils.request_within_origin(client, "POST", endpoint, json={})
                end = f"status {response.status_code}"
            except httpx2.RequestError as error:
                end = f"stopped: {error}"
            print(f"  {endpoint} answered 307 to {target}: {end}; the transport saw {seen}")


def the_sdk() -> None:
    print("\nthe SDK's HTTP transport:")
    print(f"  mcp {importlib.metadata.version('mcp')}; httpx2 {importlib.metadata.version('httpx2')}")
    print(f"  streamable_http_client{inspect.signature(streamable_http.streamable_http_client)}")
    print(f"  create_mcp_http_client{inspect.signature(_httpx_utils.create_mcp_http_client)}")
    print(f"  redirects one request may follow within its origin: {[n for n in dir(_httpx_utils) if n.isupper()]}")


def an_authority() -> None:
    print("\nwhat an authority holds:")
    ann = Authority.of(Principal("ann", kind="user"))
    print(f"  fields: {[name for name in dir(ann) if not name.startswith('_') and not callable(getattr(ann, name))]}")
    print(f"  actor {ann.actor.sub!r}; subjects {[s.sub for s in ann.subjects]}")
    print(
        f"  the system: actor {Authority.system().actor.sub!r}; anonymous: subjects {[s.sub for s in Authority.anonymous().subjects]}"
    )


the_credential()
asyncio.run(the_carrier())
asyncio.run(a_redirect())
the_sdk()
an_authority()
