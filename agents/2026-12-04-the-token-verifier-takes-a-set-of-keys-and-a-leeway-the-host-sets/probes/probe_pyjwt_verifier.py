"""Probes for PyJWTVerifier (dev @ 4cfbc4a) and PyJWT 2.15.1 behavior & timing.

Read-only against the codebase; prints reproducible findings captured in probes/output.md.
"""

from __future__ import annotations

import asyncio
import base64
import datetime
import json
import math
import time
from typing import Any

import cryptography
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt import PyJWK, PyJWKSet

from vfs.mcp.auth import ALGORITHM, MIN_RSA_KEY_BITS, PyJWTVerifier

ISSUER = "https://issuer.test"
AUDIENCE = "https://vfs.test/mcp"
SUBJECT = "member-7"


def gen_rsa(bits: int = 2048) -> tuple[rsa.RSAPrivateKey, bytes]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return priv, pub_pem


def sign(
    priv: rsa.RSAPrivateKey,
    claims: dict[str, Any],
    *,
    headers: dict[str, Any] | None = None,
) -> str:
    return jwt.encode(claims, priv, algorithm=ALGORITHM, headers=headers)


async def probe_current_verifier_gaps() -> None:
    print("## 1. Current PyJWTVerifier on dev (4cfbc4a): rotation & clock skew")
    k1_priv, k1_pub = gen_rsa(2048)
    k2_priv, k2_pub = gen_rsa(2048)

    v1 = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=k1_pub)
    v2 = PyJWTVerifier(issuer=ISSUER, audience=AUDIENCE, public_key=k2_pub)

    now = int(time.time())
    t1 = sign(k1_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600, "sub": SUBJECT}, headers={"kid": "k1"})
    t2 = sign(k2_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600, "sub": SUBJECT}, headers={"kid": "k2"})

    r11 = await v1.verify_token(t1)
    r12 = await v1.verify_token(t2)
    r21 = await v2.verify_token(t1)
    r22 = await v2.verify_token(t2)
    print(f"v1(t1) ok: {isinstance(r11, dict)} | v1(t2) err: {r12}")
    print(f"v2(t1) err: {r21} | v2(t2) ok: {isinstance(r22, dict)}")

    # Clock skew tests: 1s ahead on iat / nbf, 1s behind on exp
    t_iat_future = sign(k1_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600, "iat": now + 2, "sub": SUBJECT})
    t_nbf_future = sign(k1_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600, "nbf": now + 2, "sub": SUBJECT})
    t_exp_past = sign(k1_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now - 2, "sub": SUBJECT})
    print(f"v1(iat=+2s): {await v1.verify_token(t_iat_future)}")
    print(f"v1(nbf=+2s): {await v1.verify_token(t_nbf_future)}")
    print(f"v1(exp=-2s): {await v1.verify_token(t_exp_past)}")
    print(f"All three equal wrong-key refusal: {(await v1.verify_token(t_iat_future)) == r12}")


def probe_pyjwt_leeway() -> None:
    print("\n## 2. PyJWT 2.15.1 leeway behavior on exp / nbf / iat and edge inputs")
    priv, pub = gen_rsa(2048)
    pub_key = serialization.load_pem_public_key(pub)
    opts = {
        "require": ["iss", "exp", "aud"],
        "verify_signature": True,
        "verify_iss": True,
        "verify_aud": True,
        "verify_exp": True,
        "verify_nbf": True,
        "verify_iat": True,
        "verify_sub": False,
        "verify_jti": False,
    }

    now = int(time.time())
    cases = [
        ("exp=-10s, leeway=0", {"exp": now - 10}, 0),
        ("exp=-10s, leeway=15", {"exp": now - 10}, 15),
        ("exp=-10s, leeway=timedelta(15)", {"exp": now - 10}, datetime.timedelta(seconds=15)),
        ("exp=-10s, leeway=5", {"exp": now - 10}, 5),
        ("nbf=+10s, leeway=0", {"exp": now + 3600, "nbf": now + 10}, 0),
        ("nbf=+10s, leeway=15", {"exp": now + 3600, "nbf": now + 10}, 15),
        ("nbf=+10s, leeway=5", {"exp": now + 3600, "nbf": now + 10}, 5),
        ("iat=+10s, leeway=0", {"exp": now + 3600, "iat": now + 10}, 0),
        ("iat=+10s, leeway=15", {"exp": now + 3600, "iat": now + 10}, 15),
        ("iat=+10s, leeway=5", {"exp": now + 3600, "iat": now + 10}, 5),
    ]
    for label, extra, lw in cases:
        tok = sign(priv, {"iss": ISSUER, "aud": AUDIENCE, "sub": SUBJECT, **extra})
        try:
            jwt.decode(tok, pub_key, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=lw, options=opts)
            outcome = "ACCEPTED"
        except Exception as exc:
            outcome = f"REFUSED ({type(exc).__name__}: {exc})"
        print(f"  {label}: {outcome}")

    print("\n  PyJWT behavior on hazardous leeway inputs (unvalidated by PyJWT):")
    hazardous = [
        ("bool True (exp=-0.5s)", {"exp": now - 0.5}, True),
        ("negative -100 (exp=+50s)", {"exp": now + 50}, -100),
        ("NaN (exp=-1000s!)", {"exp": now - 1000}, float("nan")),
        ("+inf (exp=1000!)", {"exp": 1000}, float("inf")),
        ("-inf (exp=+3600s)", {"exp": now + 3600}, float("-inf")),
        ("huge 10**9 (exp=1000)", {"exp": 1000}, 10**9),
    ]
    for label, extra, lw in hazardous:
        tok = sign(priv, {"iss": ISSUER, "aud": AUDIENCE, "sub": SUBJECT, **extra})
        try:
            jwt.decode(tok, pub_key, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=lw, options=opts)
            outcome = "ACCEPTED (!)"
        except Exception as exc:
            outcome = f"REFUSED ({type(exc).__name__}: {exc})"
        print(f"  {label}: {outcome}")


def probe_unverified_header_and_jwkset() -> None:
    print("\n## 3. jwt.get_unverified_header and PyJWKSet edge cases")
    priv, pub = gen_rsa(2048)
    now = int(time.time())
    base_claims = {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600, "sub": SUBJECT}

    def raw_token(header_obj: Any) -> str:
        h = base64.urlsafe_b64encode(json.dumps(header_obj).encode()).rstrip(b"=").decode()
        p = base64.urlsafe_b64encode(json.dumps(base_claims).encode()).rstrip(b"=").decode()
        return f"{h}.{p}.AAAA"

    header_cases = [
        ("valid string kid", sign(priv, base_claims, headers={"kid": "key-2026-12"})),
        ("no kid", sign(priv, base_claims)),
        ("empty string kid", sign(priv, base_claims, headers={"kid": ""})),
        ("whitespace kid", sign(priv, base_claims, headers={"kid": "   "})),
        ("int kid", raw_token({"alg": "RS256", "kid": 123})),
        ("null kid", raw_token({"alg": "RS256", "kid": None})),
        ("list kid", raw_token({"alg": "RS256", "kid": ["k1"]})),
        ("sql-ish kid", sign(priv, base_claims, headers={"kid": "' OR 1=1 --"})),
        ("path-traversal kid", sign(priv, base_claims, headers={"kid": "../../etc/passwd"})),
        ("jku+x5u+kid", sign(priv, base_claims, headers={"kid": "k1", "jku": "https://evil.test/jwks", "x5u": "https://evil.test/c.pem"})),
        ("non-object header", raw_token(["alg", "RS256"])),
        ("bad base64 header", "!!!.abc.def"),
    ]
    for label, tok in header_cases:
        try:
            hdr = jwt.get_unverified_header(tok)
            print(f"  get_unverified_header({label}): {hdr}")
        except Exception as exc:
            print(f"  get_unverified_header({label}): RAISED {type(exc).__name__}: {exc}")

    # PyJWKSet pitfalls
    small_priv, _ = gen_rsa(1024)
    small_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(small_priv.public_key()))
    small_jwk["kid"] = "small-1024"
    ec_priv = ec.generate_private_key(ec.SECP256R1())
    ec_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(ec_priv.public_key()))
    ec_jwk["kid"] = "ec-key"
    oct_jwk = {"kty": "oct", "k": base64.urlsafe_b64encode(b"x" * 32).rstrip(b"=").decode(), "kid": "hmac-key"}
    priv_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(priv))
    priv_jwk["kid"] = "contains-private-d"

    jwkset = PyJWKSet([small_jwk, ec_jwk, oct_jwk, priv_jwk, {"kty": "garbage"}, "not-a-dict"])  # type: ignore[list-item]
    print(f"\n  PyJWKSet silently skipped garbage and loaded {len(jwkset.keys)} keys:")
    for k in jwkset.keys:
        print(f"    kid={k.key_id!r}, kty={k.key_type!r}, alg={k.algorithm_name!r}, py_type={type(k.key).__name__}")


def probe_exception_short_circuit() -> None:
    print("\n## 4. Which PyJWT exception distinguishes wrong-key from bad-claims?")
    k1_priv, k1_pub = gen_rsa(2048)
    k2_priv, k2_pub = gen_rsa(2048)
    k1_obj = serialization.load_pem_public_key(k1_pub)
    k2_obj = serialization.load_pem_public_key(k2_pub)
    opts = {
        "require": ["iss", "exp", "aud"],
        "verify_signature": True,
        "verify_iss": True,
        "verify_aud": True,
        "verify_exp": True,
        "verify_nbf": True,
        "verify_iat": True,
        "verify_sub": False,
        "verify_jti": False,
    }
    now = int(time.time())
    probes = [
        ("signed by k2, decoded with k1", sign(k2_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600}), k1_obj),
        ("signed by k1, expired", sign(k1_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now - 10}), k1_obj),
        ("signed by k1, wrong iss", sign(k1_priv, {"iss": "https://other.test", "aud": AUDIENCE, "exp": now + 3600}), k1_obj),
        ("signed by k1, wrong aud", sign(k1_priv, {"iss": ISSUER, "aud": "https://other.test", "exp": now + 3600}), k1_obj),
        ("signed by k1, alg=PS256", jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600}, k1_priv, algorithm="PS256"), k1_obj),
        ("malformed token", "a.b.c", k1_obj),
        ("signed by k1, valid (decoded with k2)", sign(k1_priv, {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600}), k2_obj),
    ]
    for label, tok, key in probes:
        try:
            jwt.decode(tok, key, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=0, options=opts)
            print(f"  {label}: OK")
        except Exception as exc:
            print(f"  {label}: {type(exc).__name__} (is InvalidSignatureError={isinstance(exc, jwt.InvalidSignatureError)})")


def probe_benchmarks() -> None:
    print("\n## 5. Performance benchmarks (RSA-2048 & RSA-4096)")
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": AUDIENCE, "exp": now + 3600, "sub": SUBJECT}
    opts = {
        "require": ["iss", "exp", "aud"],
        "verify_signature": True,
        "verify_iss": True,
        "verify_aud": True,
        "verify_exp": True,
        "verify_nbf": True,
        "verify_iat": True,
        "verify_sub": False,
        "verify_jti": False,
    }

    keys_2048 = [gen_rsa(2048) for _ in range(16)]
    parsed_2048 = [serialization.load_pem_public_key(pub) for _, pub in keys_2048]
    forger_priv, _ = gen_rsa(2048)
    valid_first = sign(keys_2048[0][0], claims, headers={"kid": "k0"})
    forged_no_kid = sign(forger_priv, claims)
    forged_known_kid = sign(forger_priv, claims, headers={"kid": "k0"})
    forged_unknown_kid = sign(forger_priv, claims, headers={"kid": "unknown"})

    iters = 500

    # Baseline: get_unverified_header
    t0 = time.perf_counter()
    for _ in range(iters):
        jwt.get_unverified_header(valid_first)
    hdr_us = (time.perf_counter() - t0) / iters * 1e6
    print(f"  jwt.get_unverified_header: {hdr_us:.1f} us/call")

    # Baseline: load_pem_public_key
    t0 = time.perf_counter()
    for _ in range(iters):
        serialization.load_pem_public_key(keys_2048[0][1])
    parse_us = (time.perf_counter() - t0) / iters * 1e6
    print(f"  load_pem_public_key (RSA-2048): {parse_us:.1f} us/key")

    # Single valid RSA-2048 decode
    t0 = time.perf_counter()
    for _ in range(iters):
        jwt.decode(valid_first, parsed_2048[0], algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=0, options=opts)
    valid_1_us = (time.perf_counter() - t0) / iters * 1e6
    print(f"  jwt.decode valid token (1 RSA-2048 key): {valid_1_us:.1f} us/call")

    # Sequential scan over N keys on forged token
    print("\n  Sequential try-all-keys on forged token (RSA-2048):")
    for n in (1, 2, 4, 8, 10, 16):
        subset = parsed_2048[:n]
        t0 = time.perf_counter()
        for _ in range(iters):
            for k in subset:
                try:
                    jwt.decode(forged_no_kid, k, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=0, options=opts)
                    break
                except jwt.InvalidSignatureError:
                    continue
        us = (time.perf_counter() - t0) / iters * 1e6
        print(f"    N={n:2d} keys: {us:7.1f} us/call  (at 20/s peak: {us * 20 / 1e4:.2f}% of 1 core; at 1000 forged/s: {us * 1000 / 1e4:.1f}% of 1 core)")

    # Keyed by kid (dict lookup)
    key_map = {f"k{i}": parsed_2048[i] for i in range(16)}
    t0 = time.perf_counter()
    for _ in range(iters):
        hdr = jwt.get_unverified_header(forged_unknown_kid)
        k = key_map.get(hdr.get("kid"))  # type: ignore[arg-type]
        assert k is None
    unknown_kid_us = (time.perf_counter() - t0) / iters * 1e6

    t0 = time.perf_counter()
    for _ in range(iters):
        hdr = jwt.get_unverified_header(forged_known_kid)
        k = key_map.get(hdr.get("kid"))  # type: ignore[arg-type]
        assert k is not None
        try:
            jwt.decode(forged_known_kid, k, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=0, options=opts)
        except jwt.InvalidSignatureError:
            pass
    known_kid_us = (time.perf_counter() - t0) / iters * 1e6

    print(f"\n  Mapping[str, RSAPublicKey] by kid (N=16):")
    print(f"    forged with unknown kid (0 RSA ops): {unknown_kid_us:.1f} us/call")
    print(f"    forged with known kid   (1 RSA op):  {known_kid_us:.1f} us/call")

    # RSA-4096 check
    k4_priv, k4_pub = gen_rsa(4096)
    k4_parsed = serialization.load_pem_public_key(k4_pub)
    t4 = sign(k4_priv, claims)
    t0 = time.perf_counter()
    for _ in range(iters):
        jwt.decode(t4, k4_parsed, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=0, options=opts)
    valid_4096_us = (time.perf_counter() - t0) / iters * 1e6
    print(f"\n  jwt.decode valid token (1 RSA-4096 key): {valid_4096_us:.1f} us/call")


async def main() -> None:
    print(f"Environment: pyjwt=={jwt.__version__}, cryptography=={cryptography.__version__}, ALGORITHM={ALGORITHM}, MIN_RSA_KEY_BITS={MIN_RSA_KEY_BITS}")
    await probe_current_verifier_gaps()
    probe_pyjwt_leeway()
    probe_unverified_header_and_jwkset()
    probe_exception_short_circuit()
    probe_benchmarks()


if __name__ == "__main__":
    asyncio.run(main())
