"""Edge-case probes for PyJWT 2.15.1: bool leeway, deep header JSON, kid validation, and timedelta conversion."""

from __future__ import annotations

import base64
import datetime
import json
import time
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from vfs.authority import MAX_TOKEN_BYTES
from vfs.mcp.auth import ALGORITHM, _DECODE_FAILURES

ISSUER = "https://issuer.test"
AUDIENCE = "https://vfs.test/mcp"
OPTS = {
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


def main() -> None:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    pub_key = serialization.load_pem_public_key(pub_pem)

    print("## 1. bool leeway=True actually grants 1s leeway in PyJWT 2.15.1")
    # Pick exp = floor(now); wait until fractional second is at least 0.1 so exp < now < exp + 1
    now_f = time.time()
    if now_f - int(now_f) < 0.1:
        time.sleep(0.15)
        now_f = time.time()
    exp_just_past = int(now_f)
    tok = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "exp": exp_just_past, "sub": "member-7"}, priv, algorithm=ALGORITHM)
    for lw_name, lw_val in [("0 (int)", 0), ("False (bool)", False), ("True (bool)", True)]:
        try:
            jwt.decode(tok, pub_key, algorithms=[ALGORITHM], issuer=ISSUER, audience=AUDIENCE, leeway=lw_val, options=OPTS)
            res = "ACCEPTED"
        except Exception as exc:
            res = f"REFUSED ({type(exc).__name__})"
        print(f"  now={now_f:.3f}, exp={exp_just_past}, leeway={lw_name}: {res}")

    print("\n## 2. Deeply nested JSON in header passed to get_unverified_header")
    deep_hdr = '{"alg":"RS256","x":' + "[" * 1_100 + "]" * 1_100 + "}"
    h_b64 = base64.urlsafe_b64encode(deep_hdr.encode()).rstrip(b"=").decode()
    p_b64 = base64.urlsafe_b64encode(b'{"iss":"a"}').rstrip(b"=").decode()
    deep_tok = f"{h_b64}.{p_b64}.AAAA"
    print(f"  deep_tok length={len(deep_tok)} (<= MAX_TOKEN_BYTES={MAX_TOKEN_BYTES}: {len(deep_tok) <= MAX_TOKEN_BYTES})")
    try:
        jwt.get_unverified_header(deep_tok)
        print("  get_unverified_header(deep_hdr): ACCEPTED")
    except _DECODE_FAILURES as exc:
        print(f"  get_unverified_header(deep_hdr): caught by _DECODE_FAILURES -> {type(exc).__name__}")

    print("\n## 3. timedelta values and total_seconds() behavior")
    samples: list[tuple[str, Any]] = [
        ("timedelta(0)", datetime.timedelta(0)),
        ("timedelta(seconds=30)", datetime.timedelta(seconds=30)),
        ("timedelta(seconds=300)", datetime.timedelta(seconds=300)),
        ("timedelta(seconds=300, microseconds=1)", datetime.timedelta(seconds=300, microseconds=1)),
        ("timedelta(seconds=-1)", datetime.timedelta(seconds=-1)),
        ("timedelta(milliseconds=500)", datetime.timedelta(milliseconds=500)),
        ("float 0.5", 0.5),
        ("int 60", 60),
    ]
    for label, val in samples:
        secs = val.total_seconds() if isinstance(val, datetime.timedelta) else val
        print(f"  {label}: total_seconds={secs!r} (type={type(secs).__name__})")

    print("\n## 4. Duplicate key bytes check (distinct PEM formatting of same RSA key)")
    pub_pkcs1 = priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.PKCS1
    )
    print(f"  SPKI PEM == PKCS1 PEM: {pub_pem == pub_pkcs1}")
    k_spki = serialization.load_pem_public_key(pub_pem)
    k_pkcs1 = serialization.load_pem_public_key(pub_pkcs1)
    print(f"  Parsed key equality (SPKI == PKCS1): {k_spki == k_pkcs1}")


if __name__ == "__main__":
    main()
