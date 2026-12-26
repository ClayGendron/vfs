"""The bearer verifier of the serving edge: one configured key, one proof failure, and the door behind it.

The consumer here is a test-local composition, the shape a serving front takes: the verifier, then the token
door when the verifier succeeds, then one ``read`` when the door succeeds. Spies count the door's calls and the
storage's dispatches, so a refusal is seen to stop each later step.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import logging
import socket
import sys
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import RSAAlgorithm

import vfs.authority
import vfs.mcp.auth
from tests.support.database_helpers import _url
from tests.support.tokens import (
    AUDIENCE,
    ISSUER,
    LIVE,
    PAST,
    lawful_claims,
    other_private_key,
    private_key,
    public_pem,
    sign,
    sign_raw,
    third_private_key,
    verifier,
)
from vfs.authority import MAX_TOKEN_BYTES, Authority, Principal, authority_from_token
from vfs.mcp import PyJWTVerifier, TokenVerifier
from vfs.mcp.auth import MAX_LEEWAY_SECONDS, MAX_PUBLIC_KEYS
from vfs.models import Entry, EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Rows, classified
from vfs.storage.backends.database import DatabaseStorage

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable

UNAUTHENTICATED = classified(ErrorKind.unauthenticated)
INVALID_IDENTITY = classified(ErrorKind.invalid, detail="invalid token identity")
MEMBER = Principal("member-7")


def _unsigned(claims: dict[str, Any]) -> str:
    def part(value: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'none', 'typ': 'JWT'})}.{part(claims)}."


def _with_raw_header(header: dict[str, Any]) -> str:
    head = base64.urlsafe_b64encode(json.dumps(header).encode()).rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps(lawful_claims()).encode()).rstrip(b"=").decode()
    return f"{head}.{body}.sig"


@dataclass
class _CryptoSpy:
    parses: list[bytes] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    decodes: list[str] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    network: list[object] = field(default_factory=list)


@pytest.fixture
def crypto_spy(monkeypatch: pytest.MonkeyPatch) -> _CryptoSpy:
    """Spy on PEM loading, RSA verification, JWT decoding, header parsing, and network calls."""
    spy = _CryptoSpy()
    real_load = vfs.mcp.auth.load_pem_public_key
    real_verify = RSAAlgorithm.verify
    real_decode = jwt.decode
    real_header = jwt.get_unverified_header

    def counted_load(data: bytes, *args: Any, **kwargs: Any) -> Any:
        spy.parses.append(data)
        return real_load(data, *args, **kwargs)

    def counted_verify(self: Any, msg: bytes, key: Any, sig: bytes) -> bool:
        spy.checks.append("rsa")
        return real_verify(self, msg, key, sig)

    def counted_decode(token: str, *args: Any, **kwargs: Any) -> Any:
        spy.decodes.append(token)
        return real_decode(token, *args, **kwargs)

    def counted_header(token: str, *args: Any, **kwargs: Any) -> Any:
        spy.headers.append(token)
        return real_header(token, *args, **kwargs)

    def no_network(*args: object, **kwargs: object) -> None:
        spy.network.append(args)
        raise OSError("no network in this test")

    monkeypatch.setattr(vfs.mcp.auth, "load_pem_public_key", counted_load)
    monkeypatch.setattr(RSAAlgorithm, "verify", counted_verify)
    monkeypatch.setattr(jwt, "decode", counted_decode)
    monkeypatch.setattr(jwt, "get_unverified_header", counted_header)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    return spy


# ---------------------------------------------------------------------------
# The twelve cases, through the whole edge
# ---------------------------------------------------------------------------

# The token each case presents, and what the consumer returns: an authority's subject and actor, or a refusal.
BEARER_CASES: dict[str, tuple[Callable[[], str], Principal | ResultError, Principal | None]] = {
    "1-plain": (lambda: sign(lawful_claims()), MEMBER, None),
    "2-service-scoped": (
        lambda: sign(lawful_claims(kind="service", scope="read run read")),
        Principal("member-7", kind="service", scopes=frozenset({"read", "run"})),
        None,
    ),
    "3-delegated": (
        lambda: sign(lawful_claims(act={"sub": "worker", "kind": "service", "act": {"sub": "prior"}})),
        MEMBER,
        Principal("worker", kind="service"),
    ),
    "4-ignored-claims": (
        lambda: sign(lawful_claims(groups=["group:private"], name="Display", provenance="system")),
        MEMBER,
        None,
    ),
    "5-system": (lambda: sign(lawful_claims(sub="system")), INVALID_IDENTITY, None),
    "6-anon": (lambda: sign(lawful_claims(sub="anon")), INVALID_IDENTITY, None),
    "7-everyone": (lambda: sign(lawful_claims(sub="*")), INVALID_IDENTITY, None),
    "8-group": (lambda: sign(lawful_claims(sub="group:private")), INVALID_IDENTITY, None),
    "9-system-actor": (lambda: sign(lawful_claims(act={"sub": "system"})), INVALID_IDENTITY, None),
    "10-bad-signature": (lambda: sign(lawful_claims(), key=other_private_key()), UNAUTHENTICATED, None),
    "11-expired": (lambda: sign(lawful_claims(exp=PAST)), UNAUTHENTICATED, None),
    "12-no-audience": (lambda: sign(lawful_claims(aud=None)), UNAUTHENTICATED, None),
}


class _Edge:
    """Verifier, then door, then one read, with each later step counted."""

    def __init__(self, storage: DatabaseStorage, monkeypatch: pytest.MonkeyPatch) -> None:
        self.storage = storage
        self.door_calls = 0
        self.dispatched: list[Authority] = []
        door = vfs.authority.authority_from_token
        read = storage.read

        def counted_door(claims: Any) -> Authority | ResultError:
            self.door_calls += 1
            return door(claims)

        async def counted_read(**kwargs: Any) -> Rows[EntryRow]:
            self.dispatched.append(kwargs["authority"])
            return await read(**kwargs)

        monkeypatch.setattr(vfs.authority, "authority_from_token", counted_door)
        monkeypatch.setattr(storage, "read", counted_read)

    async def serve(self, verifier: TokenVerifier, token: str) -> Rows[EntryRow] | ResultError:
        verified = await verifier.verify_token(token)
        if isinstance(verified, ResultError):
            return verified
        authority = vfs.authority.authority_from_token(verified)
        if isinstance(authority, ResultError):
            return authority
        return await self.storage.read(path=Path("/open.md"), authority=authority)


@pytest.mark.parametrize(("token", "expected", "actor"), BEARER_CASES.values(), ids=BEARER_CASES.keys())
async def test_a_bearer_reaches_only_its_expected_outcome(
    token: Callable[[], str],
    expected: Principal | ResultError,
    actor: Principal | None,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = DatabaseStorage(url=_url(tmp_path))
    assert (await storage.write(entries=[Entry(path=Path("/open.md"), content="open")])).success is True
    edge = _Edge(storage, monkeypatch)
    outcome = await edge.serve(verifier(), token())
    await storage.close()
    if isinstance(expected, ResultError):
        assert outcome == expected
        assert edge.dispatched == []
        assert edge.door_calls == (0 if expected == UNAUTHENTICATED else 1)
        return
    assert isinstance(outcome, Rows) and edge.door_calls == 1
    [authority] = edge.dispatched
    assert authority.subjects == frozenset({expected}) and authority.actor == (actor or expected)
    assert (authority.provenance, authority.source_identity) == ("edge", "member-7")


# ---------------------------------------------------------------------------
# One proof failure
# ---------------------------------------------------------------------------

_BASE = {"iss": ISSUER, "aud": AUDIENCE, "exp": LIVE, "sub": "member-7"}


def _raw(**fields: str) -> str:
    """A payload written by hand: each field's JSON text as given, over the lawful claims."""
    merged = {name: json.dumps(value) for name, value in _BASE.items()} | fields
    return sign_raw("{" + ",".join(f"{json.dumps(name)}:{text}" for name, text in merged.items()) + "}")


REFUSED_TOKENS: dict[str, Callable[[], str]] = {
    "empty": lambda: "",
    "garbage": lambda: "not-a-token",
    "three-dots": lambda: "a.b.c",
    "bad-header": lambda: "eyJhbGciOi." + sign(lawful_claims()).split(".", 1)[1],
    "non-ascii": lambda: sign(lawful_claims()) + "é",
    "wrong-key": lambda: sign(lawful_claims(), key=other_private_key()),
    "unsigned": lambda: _unsigned(lawful_claims()),
    "hmac": lambda: jwt.encode(lawful_claims(), "a-shared-secret-of-thirty-two-bytes", algorithm="HS256"),
    "pss": lambda: jwt.encode(lawful_claims(), private_key(), algorithm="PS256"),
    "unknown-issuer": lambda: sign(lawful_claims(iss="https://elsewhere.test")),
    "issuer-prefix": lambda: sign(lawful_claims(iss=ISSUER[:-1])),
    "missing-issuer": lambda: sign(lawful_claims(iss=None)),
    "issuer-list": lambda: _raw(iss=json.dumps([ISSUER])),
    "missing-expiry": lambda: sign(lawful_claims(exp=None)),
    "past-expiry": lambda: sign(lawful_claims(exp=PAST)),
    "string-expiry": lambda: sign(lawful_claims(exp=str(LIVE))),
    "boolean-expiry": lambda: _raw(exp="true"),
    "infinite-expiry": lambda: _raw(exp="Infinity"),
    "nan-expiry": lambda: _raw(exp="NaN"),
    "future-not-before": lambda: sign(lawful_claims(nbf=LIVE)),
    "boolean-not-before": lambda: _raw(nbf="false"),
    "boolean-issued-at": lambda: _raw(iat="true"),
    "infinite-issued-at": lambda: _raw(iat="-Infinity"),
    "future-issued-at": lambda: sign(lawful_claims(iat=LIVE)),
    "absent-audience": lambda: sign(lawful_claims(aud=None)),
    "wrong-audience": lambda: sign(lawful_claims(aud="https://client.test")),
    "audience-number": lambda: sign(lawful_claims(aud=5)),
    "audience-array-without": lambda: sign(lawful_claims(aud=["https://client.test"])),
    "audience-array-of-numbers": lambda: sign(lawful_claims(aud=[5])),
    "deep-json": lambda: sign_raw("[" * 1_100 + "]" * 1_100),
    "array-payload": lambda: sign_raw("[1, 2]"),
}


@pytest.mark.parametrize("token", REFUSED_TOKENS.values(), ids=REFUSED_TOKENS.keys())
async def test_verification_failures_are_indistinguishable(
    token: Callable[[], str], caplog: pytest.LogCaptureFixture
) -> None:
    bearer = token()
    with caplog.at_level(logging.DEBUG):
        refused = await verifier().verify_token(bearer)
    assert refused == UNAUTHENTICATED
    assert isinstance(refused, ResultError) and (refused.path, refused.source, refused.data) == (None, None, None)
    if bearer:
        assert bearer not in caplog.text and bearer not in repr(refused)


@pytest.mark.parametrize("failure", [RecursionError, OverflowError, TypeError, ValueError, jwt.PyJWTError])
async def test_every_decoder_failure_is_the_one_refusal(
    failure: type[Exception], monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(*args: object, **kwargs: object) -> None:
        raise failure("decoder")

    monkeypatch.setattr(jwt, "decode", failing)
    assert await verifier().verify_token(sign(lawful_claims())) == UNAUTHENTICATED


async def test_dates_are_checked_with_no_leeway(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []
    decode = jwt.decode

    def spied(token: str, *args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("leeway"))
        return decode(token, *args, **kwargs)

    monkeypatch.setattr(jwt, "decode", spied)
    assert not isinstance(await verifier().verify_token(sign(lawful_claims())), ResultError)
    assert seen == [0]


async def test_a_lawful_token_yields_its_claims_alone(caplog: pytest.LogCaptureFixture) -> None:
    claims = lawful_claims(aud=["https://client.test", AUDIENCE], canary="canary-1729", iat=PAST, nbf=PAST)
    bearer = sign(claims)
    with caplog.at_level(logging.DEBUG):
        verified = await verifier().verify_token(bearer)
    assert verified == claims
    assert bearer not in caplog.text


@pytest.mark.parametrize("subject", [7, None, ["member-7"]], ids=["int", "none", "list"])
async def test_a_signed_malformed_subject_is_left_to_the_door(subject: Any) -> None:
    verified = await verifier().verify_token(sign(lawful_claims(sub=subject, jti=9)))
    assert not isinstance(verified, ResultError)
    assert authority_from_token(verified) == INVALID_IDENTITY


# ---------------------------------------------------------------------------
# One key, one check, no network
# ---------------------------------------------------------------------------


async def test_single_key_verifier_parses_once_without_network(crypto_spy: _CryptoSpy) -> None:
    edge = verifier()
    hints = {"kid": "unknown-key", "jku": "https://keys.test/jwks.json", "x5u": "https://keys.test/cert.pem"}
    admitted = [sign(lawful_claims(), headers=hints), sign(lawful_claims()), sign(lawful_claims(kind="service"))]
    for bearer in admitted:
        assert not isinstance(await edge.verify_token(bearer), ResultError)
    assert (len(crypto_spy.parses), len(crypto_spy.checks), crypto_spy.network) == (1, len(admitted), [])


@pytest.mark.parametrize(
    "token",
    [
        lambda: "x" * (MAX_TOKEN_BYTES + 1),
        lambda: jwt.encode(lawful_claims(), private_key(), algorithm="PS256"),
    ],
    ids=["oversize", "wrong-alg"],
)
async def test_single_key_verifier_skips_rsa_check_for_rejected_envelope(
    token: Callable[[], str],
    crypto_spy: _CryptoSpy,
) -> None:
    edge = verifier()
    assert await edge.verify_token(token()) == UNAUTHENTICATED
    assert (len(crypto_spy.checks), crypto_spy.network) == (0, [])


async def test_oversize_token_refuses_before_ascii_scan_or_decode(crypto_spy: _CryptoSpy) -> None:
    scanned: list[str] = []

    class Watched(str):
        __slots__ = ()

        def isascii(self) -> bool:
            scanned.append("isascii")
            return str.isascii(self)

    edge = verifier()
    assert await edge.verify_token(Watched("a" * (MAX_TOKEN_BYTES + 1))) == UNAUTHENTICATED
    assert (crypto_spy.decodes, scanned) == ([], [])


async def test_max_size_ascii_token_reaches_decode(crypto_spy: _CryptoSpy) -> None:
    edge = verifier()
    assert await edge.verify_token("a" * MAX_TOKEN_BYTES) == UNAUTHENTICATED
    assert len(crypto_spy.decodes) == 1


@pytest.mark.parametrize("token", ["é" * 8, ""], ids=["non-ascii", "empty"])
async def test_non_ascii_or_empty_token_refuses_before_decode(token: str, crypto_spy: _CryptoSpy) -> None:
    edge = verifier()
    assert await edge.verify_token(token) == UNAUTHENTICATED
    assert crypto_spy.decodes == []


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def _pem_of(key: rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _private_pem() -> bytes:
    return private_key().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


BAD_SETTINGS: dict[str, dict[str, Any]] = {
    "blank-issuer": {"issuer": ""},
    "space-issuer": {"issuer": "   "},
    "issuer-not-a-string": {"issuer": None},
    "blank-audience": {"audience": ""},
    "space-audience": {"audience": " \t"},
    "audience-not-a-string": {"audience": [AUDIENCE]},
    "empty-key": {"public_key": b""},
    "key-not-pem": {"public_key": b"not a key"},
    "key-as-text": {"public_key": "-----BEGIN PUBLIC KEY-----"},
    "private-key": {"public_key": _private_pem},
    "small-rsa-key": {"public_key": lambda: _pem_of(rsa.generate_private_key(public_exponent=65537, key_size=1024))},
    "ec-key": {"public_key": lambda: _pem_of(ec.generate_private_key(ec.SECP256R1()))},
}


@pytest.mark.parametrize("change", BAD_SETTINGS.values(), ids=BAD_SETTINGS.keys())
def test_invalid_configuration_fails_at_construction(change: dict[str, Any]) -> None:
    settings: dict[str, Any] = {"issuer": ISSUER, "audience": AUDIENCE, "public_key": public_pem()}
    settings |= {name: value() if callable(value) else value for name, value in change.items()}
    with pytest.raises(ValueError, match="verifier") as raised:
        PyJWTVerifier(**settings)
    assert raised.value.__cause__ is None and "KEY" not in str(raised.value)


def test_the_shipped_verifier_meets_the_protocol() -> None:
    assert isinstance(verifier(), TokenVerifier)


# ---------------------------------------------------------------------------
# The serving extra
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missing", ["jwt", "cryptography.exceptions"])
def test_a_missing_extra_is_named_on_import(missing: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The module's source runs as a copy no other test can import, so ``vfs.mcp.auth`` itself stays whole."""
    monkeypatch.setitem(sys.modules, missing, None)
    spec = importlib.util.spec_from_file_location("vfs_mcp_auth_without_extra", vfs.mcp.auth.__file__)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ImportError, match=r"install vfs-py\[mcp\]$") as raised:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert isinstance(raised.value.__cause__, ImportError)
    assert "vfs_mcp_auth_without_extra" not in sys.modules
    assert sys.modules["vfs.mcp.auth"] is vfs.mcp.auth


# ---------------------------------------------------------------------------
# Key sets (sequence and kid mapping) and configured leeway
# ---------------------------------------------------------------------------


def _pkcs1_pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.PKCS1)


async def test_sequence_key_set_admits_rotated_keys_independently_of_caller_list(crypto_spy: _CryptoSpy) -> None:
    new_key, old_key = private_key(), other_private_key()
    key_list = [public_pem(new_key), public_pem(old_key)]
    edge = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=key_list)
    assert len(crypto_spy.parses) == 2

    # Mutating the caller's list after construction has no effect.
    key_list.clear()

    hints = {"kid": "unknown", "jku": "https://keys.test/jwks.json", "x5u": "https://keys.test/cert.pem"}
    assert not isinstance(await edge.verify_token(sign(lawful_claims(), key=new_key, headers=hints)), ResultError)
    assert len(crypto_spy.checks) == 1

    assert not isinstance(await edge.verify_token(sign(lawful_claims(), key=old_key, headers=hints)), ResultError)
    assert len(crypto_spy.checks) == 3
    assert crypto_spy.network == []


async def test_sequence_key_set_refuses_untrusted_key_after_trying_all_keys(crypto_spy: _CryptoSpy) -> None:
    new_key, old_key, third_key = private_key(), other_private_key(), third_private_key()
    edge = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=[public_pem(new_key), public_pem(old_key)])
    assert await edge.verify_token(sign(lawful_claims(), key=third_key)) == UNAUTHENTICATED
    assert len(crypto_spy.checks) == 2


@pytest.mark.parametrize(
    "claims",
    [
        lambda: lawful_claims(exp=PAST),
        lambda: lawful_claims(iss="https://other.test"),
    ],
    ids=["expired", "wrong-issuer"],
)
async def test_sequence_key_set_stops_on_non_signature_claim_failure(
    claims: Callable[[], dict[str, Any]],
    crypto_spy: _CryptoSpy,
) -> None:
    new_key, old_key = private_key(), other_private_key()
    edge = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=[public_pem(new_key), public_pem(old_key)])
    assert await edge.verify_token(sign(claims(), key=new_key)) == UNAUTHENTICATED
    assert len(crypto_spy.checks) == 1


@pytest.mark.parametrize(
    "token",
    [
        lambda: jwt.encode(lawful_claims(), private_key(), algorithm="PS256"),
        lambda: "not.a.jwt",
    ],
    ids=["wrong-alg", "malformed"],
)
async def test_sequence_key_set_skips_rsa_for_bad_envelope(
    token: Callable[[], str],
    crypto_spy: _CryptoSpy,
) -> None:
    edge = PyJWTVerifier(
        issuer=ISSUER,
        audience=AUDIENCE,
        public_keys=[public_pem(private_key()), public_pem(other_private_key())],
    )
    assert await edge.verify_token(token()) == UNAUTHENTICATED
    assert (crypto_spy.checks, crypto_spy.network) == ([], [])


async def test_sequence_key_set_deduplicates_equivalent_pems(crypto_spy: _CryptoSpy) -> None:
    new_key, third_key = private_key(), third_private_key()
    dedup = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=[public_pem(new_key), _pkcs1_pem(new_key)])
    assert await dedup.verify_token(sign(lawful_claims(), key=third_key)) == UNAUTHENTICATED
    assert len(crypto_spy.checks) == 1


async def test_kid_mapping_verifies_matching_key_without_network(crypto_spy: _CryptoSpy) -> None:
    new_key, old_key = private_key(), other_private_key()
    key_map = {"k2": public_pem(new_key), "k1": public_pem(old_key)}
    edge = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=key_map)
    key_map.clear()

    extra_headers = {"jku": "https://keys.test/jwks.json", "x5u": "https://keys.test/cert.pem"}
    assert not isinstance(
        await edge.verify_token(sign(lawful_claims(), key=new_key, headers={"kid": "k2", **extra_headers})),
        ResultError,
    )
    assert not isinstance(
        await edge.verify_token(sign(lawful_claims(), key=old_key, headers={"kid": "k1", **extra_headers})),
        ResultError,
    )
    assert (len(crypto_spy.checks), len(crypto_spy.decodes), crypto_spy.network) == (2, 2, [])


BAD_KID_TOKENS: dict[str, Callable[[], str]] = {
    "absent-kid": lambda: sign(lawful_claims(), key=private_key()),
    "unknown-kid": lambda: sign(lawful_claims(), key=private_key(), headers={"kid": "unknown"}),
    "sqli-kid": lambda: sign(lawful_claims(), key=private_key(), headers={"kid": "' OR 1=1 --"}),
    "traversal-kid": lambda: sign(lawful_claims(), key=private_key(), headers={"kid": "../../etc/passwd"}),
    "empty-kid": lambda: sign(lawful_claims(), key=private_key(), headers={"kid": ""}),
    "int-kid": lambda: _with_raw_header({"alg": "RS256", "kid": 123}),
    "none-kid": lambda: _with_raw_header({"alg": "RS256", "kid": None}),
    "list-kid": lambda: _with_raw_header({"alg": "RS256", "kid": ["k1"]}),
    "malformed-jwt": lambda: "not.a.jwt",
}


@pytest.mark.parametrize("token", BAD_KID_TOKENS.values(), ids=BAD_KID_TOKENS.keys())
async def test_kid_mapping_rejects_unmatched_kid_without_decode(
    token: Callable[[], str],
    crypto_spy: _CryptoSpy,
) -> None:
    edge = PyJWTVerifier(
        issuer=ISSUER,
        audience=AUDIENCE,
        public_keys={"k2": public_pem(private_key()), "k1": public_pem(other_private_key())},
    )
    assert await edge.verify_token(token()) == UNAUTHENTICATED
    assert (crypto_spy.checks, crypto_spy.decodes) == ([], [])


@pytest.mark.parametrize(
    "token",
    ["x" * (MAX_TOKEN_BYTES + 1), "", "é" * 8],
    ids=["oversize", "empty", "non-ascii"],
)
async def test_kid_mapping_enforces_token_gate_before_header_parse(token: str, crypto_spy: _CryptoSpy) -> None:
    edge = PyJWTVerifier(
        issuer=ISSUER,
        audience=AUDIENCE,
        public_keys={"k2": public_pem(private_key()), "k1": public_pem(other_private_key())},
    )
    assert await edge.verify_token(token) == UNAUTHENTICATED
    assert crypto_spy.headers == []


async def test_kid_mapping_does_not_fall_back_on_signature_mismatch(crypto_spy: _CryptoSpy) -> None:
    new_key, old_key = private_key(), other_private_key()
    edge = PyJWTVerifier(
        issuer=ISSUER,
        audience=AUDIENCE,
        public_keys={"k2": public_pem(new_key), "k1": public_pem(old_key)},
    )
    assert await edge.verify_token(sign(lawful_claims(), key=new_key, headers={"kid": "k1"})) == UNAUTHENTICATED
    assert len(crypto_spy.checks) == 1


@pytest.mark.parametrize("failure", [jwt.InvalidTokenError, ValueError, TypeError, OverflowError, RecursionError])
async def test_kid_mapping_maps_header_parse_errors_to_unauthenticated(
    failure: type[Exception],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    new_key = private_key()
    edge = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys={"k2": public_pem(new_key)})

    def broken_header(*args: object, **kwargs: object) -> Any:
        raise failure("header error")

    monkeypatch.setattr(jwt, "get_unverified_header", broken_header)
    assert await edge.verify_token(sign(lawful_claims(), key=new_key, headers={"kid": "k2"})) == UNAUTHENTICATED


LEEWAY_CASES: list[tuple[Any, float]] = [
    (0, 0.0),
    (30, 30.0),
    (1.5, 1.5),
    (timedelta(seconds=45), 45.0),
    (MAX_LEEWAY_SECONDS, float(MAX_LEEWAY_SECONDS)),
]


@pytest.mark.parametrize(("configured", "expected"), LEEWAY_CASES)
async def test_configured_leeway_forwarded_for_sequence_key_set(
    configured: Any,
    expected: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[object] = []
    real_decode = jwt.decode

    def spied(token: str, *args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("leeway"))
        return real_decode(token, *args, **kwargs)

    monkeypatch.setattr(jwt, "decode", spied)
    seq_v = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys=[public_pem()], leeway=configured)
    assert not isinstance(await seq_v.verify_token(sign(lawful_claims())), ResultError)
    assert seen == [expected] and isinstance(seen[0], float)


@pytest.mark.parametrize(("configured", "expected"), LEEWAY_CASES)
async def test_configured_leeway_forwarded_for_kid_mapping(
    configured: Any,
    expected: float,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[object] = []
    real_decode = jwt.decode

    def spied(token: str, *args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("leeway"))
        return real_decode(token, *args, **kwargs)

    monkeypatch.setattr(jwt, "decode", spied)
    kid_v = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_keys={"k1": public_pem()}, leeway=configured)
    assert not isinstance(await kid_v.verify_token(sign(lawful_claims(), headers={"kid": "k1"})), ResultError)
    assert seen == [expected] and isinstance(seen[0], float)


@pytest.mark.parametrize(
    "bad_date",
    [
        f'{{"iss":"{ISSUER}","aud":"{AUDIENCE}","exp":{LIVE},"nbf":true,"sub":"m"}}',
        f'{{"iss":"{ISSUER}","aud":"{AUDIENCE}","exp":{LIVE},"iat":false,"sub":"m"}}',
        f'{{"iss":"{ISSUER}","aud":"{AUDIENCE}","exp":Infinity,"sub":"m"}}',
    ],
    ids=["bool-nbf", "bool-iat", "inf-exp"],
)
async def test_non_finite_or_boolean_dates_refused_with_nonzero_leeway(bad_date: str) -> None:
    relaxed = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=public_pem(), leeway=60)
    assert await relaxed.verify_token(sign_raw(bad_date)) == UNAUTHENTICATED


BAD_KEY_SETS: dict[str, dict[str, Any]] = {
    "neither-key-nor-keys": {},
    "both-key-and-keys": {"public_key": public_pem, "public_keys": lambda: [public_pem()]},
    "empty-seq": {"public_keys": []},
    "empty-map": {"public_keys": {}},
    "bytes-seq": {"public_keys": public_pem},
    "bytearray-seq": {"public_keys": lambda: bytearray(public_pem())},
    "str-seq": {"public_keys": "-----BEGIN PUBLIC KEY-----"},
    "set-seq": {"public_keys": lambda: {public_pem()}},
    "generator-seq": {"public_keys": lambda: (pem for pem in (public_pem(),))},
    "too-many-distinct-seq": {"public_keys": lambda: [public_pem()] * (MAX_PUBLIC_KEYS + 1)},
    "too-many-distinct-keys-seq": {
        "public_keys": lambda: [
            public_pem(private_key()),
            public_pem(other_private_key()),
            public_pem(third_private_key()),
            *[public_pem() for _ in range(MAX_PUBLIC_KEYS - 2)],
        ]
    },
    "too-many-map": {"public_keys": lambda: {f"k{i}": public_pem() for i in range(MAX_PUBLIC_KEYS + 1)}},
    "seq-private-pem": {"public_keys": lambda: [_private_pem()]},
    "seq-small-rsa": {"public_keys": lambda: [_pem_of(rsa.generate_private_key(public_exponent=65537, key_size=1024))]},
    "seq-ec-pem": {"public_keys": lambda: [_pem_of(ec.generate_private_key(ec.SECP256R1()))]},
    "seq-corrupt": {"public_keys": [b"not a key"]},
    "seq-str": {"public_keys": ["-----BEGIN PUBLIC KEY-----"]},
    "map-empty-kid": {"public_keys": lambda: {"": public_pem()}},
    "map-space-kid": {"public_keys": lambda: {"   ": public_pem()}},
    "map-none-kid": {"public_keys": lambda: {None: public_pem()}},
    "map-int-kid": {"public_keys": lambda: {123: public_pem()}},
    "map-bad-pem": {"public_keys": {"k1": b"not a key"}},
}

BAD_LEEWAYS: dict[str, dict[str, Any]] = {
    "leeway-true": {"public_key": public_pem, "leeway": True},
    "leeway-false": {"public_key": public_pem, "leeway": False},
    "leeway-neg-int": {"public_key": public_pem, "leeway": -1},
    "leeway-neg-float": {"public_key": public_pem, "leeway": -0.001},
    "leeway-neg-td": {"public_key": public_pem, "leeway": timedelta(seconds=-1)},
    "leeway-nan": {"public_key": public_pem, "leeway": float("nan")},
    "leeway-inf": {"public_key": public_pem, "leeway": float("inf")},
    "leeway-ninf": {"public_key": public_pem, "leeway": float("-inf")},
    "leeway-over-max": {"public_key": public_pem, "leeway": MAX_LEEWAY_SECONDS + 1},
    "leeway-huge-pos-int": {"public_key": public_pem, "leeway": 10**400},
    "leeway-huge-neg-int": {"public_key": public_pem, "leeway": -(10**400)},
    "leeway-over-max-td": {"public_key": public_pem, "leeway": timedelta(seconds=MAX_LEEWAY_SECONDS, microseconds=1)},
    "leeway-none": {"public_key": public_pem, "leeway": None},
    "leeway-str": {"public_key": public_pem, "leeway": "30"},
}


@pytest.mark.parametrize("change", BAD_KEY_SETS.values(), ids=BAD_KEY_SETS.keys())
def test_invalid_key_set_fails_at_construction(change: dict[str, Any]) -> None:
    settings: dict[str, Any] = {"issuer": ISSUER, "audience": AUDIENCE}
    settings |= {name: value() if callable(value) else value for name, value in change.items()}
    with pytest.raises(ValueError, match="verifier") as raised:
        PyJWTVerifier(**settings)
    assert raised.value.__cause__ is None and "KEY" not in str(raised.value)


@pytest.mark.parametrize("change", BAD_LEEWAYS.values(), ids=BAD_LEEWAYS.keys())
def test_invalid_leeway_fails_at_construction(change: dict[str, Any]) -> None:
    settings: dict[str, Any] = {"issuer": ISSUER, "audience": AUDIENCE}
    settings |= {name: value() if callable(value) else value for name, value in change.items()}
    with pytest.raises(ValueError, match="verifier") as raised:
        PyJWTVerifier(**settings)
    assert raised.value.__cause__ is None and "KEY" not in str(raised.value)


async def test_huge_integer_exp_claim_is_handled_without_overflow() -> None:
    v = PyJWTVerifier(public_key=public_pem(), issuer=ISSUER, audience=AUDIENCE)
    token = sign(lawful_claims(exp=10**400))
    outcome = await v.verify_token(token)
    assert isinstance(outcome, dict) and outcome["exp"] == 10**400
