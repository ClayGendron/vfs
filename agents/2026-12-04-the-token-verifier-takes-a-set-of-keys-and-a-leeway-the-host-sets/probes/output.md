# Probe outputs: PyJWTVerifier at `4cfbc4a` and PyJWT `2.15.1`

Executed on 2026-12-10 against `dev` (`4cfbc4a`) in `.venv` (`pyjwt==2.15.1`, `cryptography==51.0.1`, Python 3.13).

## Commands run

```bash
timeout 60 uv run python agents/2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/probes/probe_pyjwt_verifier.py
timeout 30 uv run python agents/2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/probes/probe_edge_cases.py
```

## Output of `probe_pyjwt_verifier.py`

```text
Environment: pyjwt==2.15.1, cryptography==51.0.1, ALGORITHM=RS256, MIN_RSA_KEY_BITS=2048
## 1. Current PyJWTVerifier on dev (4cfbc4a): rotation & clock skew
v1(t1) ok: True | v1(t2) err: kind=<ErrorKind.unauthenticated: 'vfs.unauthenticated'> message='Unauthenticated' severity=<Severity.error: 'error'> path=None source=None data=None retryable=False
v2(t1) err: kind=<ErrorKind.unauthenticated: 'vfs.unauthenticated'> message='Unauthenticated' severity=<Severity.error: 'error'> path=None source=None data=None retryable=False | v2(t2) ok: True
v1(iat=+2s): kind=<ErrorKind.unauthenticated: 'vfs.unauthenticated'> message='Unauthenticated' severity=<Severity.error: 'error'> path=None source=None data=None retryable=False
v1(nbf=+2s): kind=<ErrorKind.unauthenticated: 'vfs.unauthenticated'> message='Unauthenticated' severity=<Severity.error: 'error'> path=None source=None data=None retryable=False
v1(exp=-2s): kind=<ErrorKind.unauthenticated: 'vfs.unauthenticated'> message='Unauthenticated' severity=<Severity.error: 'error'> path=None source=None data=None retryable=False
All three equal wrong-key refusal: True

## 2. PyJWT 2.15.1 leeway behavior on exp / nbf / iat and edge inputs
  exp=-10s, leeway=0: REFUSED (ExpiredSignatureError: Signature has expired)
  exp=-10s, leeway=15: ACCEPTED
  exp=-10s, leeway=timedelta(15): ACCEPTED
  exp=-10s, leeway=5: REFUSED (ExpiredSignatureError: Signature has expired)
  nbf=+10s, leeway=0: REFUSED (ImmatureSignatureError: The token is not yet valid (nbf))
  nbf=+10s, leeway=15: ACCEPTED
  nbf=+10s, leeway=5: REFUSED (ImmatureSignatureError: The token is not yet valid (nbf))
  iat=+10s, leeway=0: REFUSED (ImmatureSignatureError: The token is not yet valid (iat))
  iat=+10s, leeway=15: ACCEPTED
  iat=+10s, leeway=5: REFUSED (ImmatureSignatureError: The token is not yet valid (iat))

  PyJWT behavior on hazardous leeway inputs (unvalidated by PyJWT):
  bool True (exp=-0.5s): REFUSED (ExpiredSignatureError: Signature has expired)
  negative -100 (exp=+50s): REFUSED (ExpiredSignatureError: Signature has expired)
  NaN (exp=-1000s!): ACCEPTED (!)
  +inf (exp=1000!): ACCEPTED (!)
  -inf (exp=+3600s): REFUSED (ExpiredSignatureError: Signature has expired)
  huge 10**9 (exp=1000): REFUSED (ExpiredSignatureError: Signature has expired)

## 3. jwt.get_unverified_header and PyJWKSet edge cases
  get_unverified_header(valid string kid): {'alg': 'RS256', 'kid': 'key-2026-12', 'typ': 'JWT'}
  get_unverified_header(no kid): {'alg': 'RS256', 'typ': 'JWT'}
  get_unverified_header(empty string kid): {'alg': 'RS256', 'kid': '', 'typ': 'JWT'}
  get_unverified_header(whitespace kid): {'alg': 'RS256', 'kid': '   ', 'typ': 'JWT'}
  get_unverified_header(int kid): RAISED InvalidTokenError: Key ID header parameter must be a string
  get_unverified_header(null kid): RAISED InvalidTokenError: Key ID header parameter must be a string
  get_unverified_header(list kid): RAISED InvalidTokenError: Key ID header parameter must be a string
  get_unverified_header(sql-ish kid): {'alg': 'RS256', 'kid': "' OR 1=1 --", 'typ': 'JWT'}
  get_unverified_header(path-traversal kid): {'alg': 'RS256', 'kid': '../../etc/passwd', 'typ': 'JWT'}
  get_unverified_header(jku+x5u+kid): {'alg': 'RS256', 'jku': 'https://evil.test/jwks', 'kid': 'k1', 'typ': 'JWT', 'x5u': 'https://evil.test/c.pem'}
  get_unverified_header(non-object header): RAISED DecodeError: Invalid header string: must be a json object
  get_unverified_header(bad base64 header): RAISED DecodeError: Invalid header padding

  PyJWKSet silently skipped garbage and loaded 4 keys:
    kid='small-1024', kty='RSA', alg='RS256', py_type=RSAPublicKey
    kid='ec-key', kty='EC', alg='ES256', py_type=ECPublicKey
    kid='hmac-key', kty='oct', alg='HS256', py_type=bytes
    kid='contains-private-d', kty='RSA', alg='RS256', py_type=RSAPrivateKey

## 4. Which PyJWT exception distinguishes wrong-key from bad-claims?
  signed by k2, decoded with k1: InvalidSignatureError (is InvalidSignatureError=True)
  signed by k1, expired: ExpiredSignatureError (is InvalidSignatureError=False)
  signed by k1, wrong iss: InvalidIssuerError (is InvalidSignatureError=False)
  signed by k1, wrong aud: InvalidAudienceError (is InvalidSignatureError=False)
  signed by k1, alg=PS256: InvalidAlgorithmError (is InvalidSignatureError=False)
  malformed token: DecodeError (is InvalidSignatureError=False)
  signed by k1, valid (decoded with k2): InvalidSignatureError (is InvalidSignatureError=True)

## 5. Performance benchmarks (RSA-2048 & RSA-4096)
  jwt.get_unverified_header: 50.8 us/call
  load_pem_public_key (RSA-2048): 7.4 us/key
  jwt.decode valid token (1 RSA-2048 key): 118.8 us/call

  Sequential try-all-keys on forged token (RSA-2048):
    N= 1 keys:   109.8 us/call  (at 20/s peak: 0.22% of 1 core; at 1000 forged/s: 11.0% of 1 core)
    N= 2 keys:   218.1 us/call  (at 20/s peak: 0.44% of 1 core; at 1000 forged/s: 21.8% of 1 core)
    N= 4 keys:   439.1 us/call  (at 20/s peak: 0.88% of 1 core; at 1000 forged/s: 43.9% of 1 core)
    N= 8 keys:   889.5 us/call  (at 20/s peak: 1.78% of 1 core; at 1000 forged/s: 89.0% of 1 core)
    N=10 keys:  1117.3 us/call  (at 20/s peak: 2.23% of 1 core; at 1000 forged/s: 111.7% of 1 core)
    N=16 keys:  1753.5 us/call  (at 20/s peak: 3.51% of 1 core; at 1000 forged/s: 175.4% of 1 core)

  Mapping[str, RSAPublicKey] by kid (N=16):
    forged with unknown kid (0 RSA ops): 49.2 us/call
    forged with known kid   (1 RSA op):  169.9 us/call

  jwt.decode valid token (1 RSA-4096 key): 244.2 us/call
```

## Output of `probe_edge_cases.py`

```text
## 1. bool leeway=True actually grants 1s leeway in PyJWT 2.15.1
  now=1796939205.941, exp=1796939205, leeway=0 (int): REFUSED (ExpiredSignatureError)
  now=1796939205.941, exp=1796939205, leeway=False (bool): REFUSED (ExpiredSignatureError)
  now=1796939205.941, exp=1796939205, leeway=True (bool): ACCEPTED

## 2. Deeply nested JSON in header passed to get_unverified_header
  deep_tok length=2981 (<= MAX_TOKEN_BYTES=16384: True)
  get_unverified_header(deep_hdr): ACCEPTED

## 3. timedelta values and total_seconds() behavior
  timedelta(0): total_seconds=0.0 (type=float)
  timedelta(seconds=30): total_seconds=30.0 (type=float)
  timedelta(seconds=300): total_seconds=300.0 (type=float)
  timedelta(seconds=300, microseconds=1): total_seconds=300.000001 (type=float)
  timedelta(seconds=-1): total_seconds=-1.0 (type=float)
  timedelta(milliseconds=500): total_seconds=0.5 (type=float)
  float 0.5: total_seconds=0.5 (type=float)
  int 60: total_seconds=60 (type=int)

## 4. Duplicate key bytes check (distinct PEM formatting of same RSA key)
  SPKI PEM == PKCS1 PEM: False
  Parsed key equality (SPKI == PKCS1): True
```

## Key empirical takeaways

1. **Rotation and skew gaps reproduced on `dev` (`4cfbc4a`).** A single-key `PyJWTVerifier` refuses tokens from a rotated key, and a 2-second skew on `iat`, `nbf`, or `exp` produces the exact same `vfs.unauthenticated` refusal as a wrong key.
2. **PyJWT `2.15.1` leaves `leeway` unvalidated, creating an expiry-bypass hazard.** Passing `float("nan")` makes `exp <= (now - leeway)`, `nbf > (now + leeway)`, and `iat > (now + leeway)` evaluate `False`, accepting a token expired 1,000 seconds ago. Passing `float("inf")` accepts a token from 1970. Passing `bool` `True` grants 1 second of leeway (`exp=1796939205` accepted at `now=1796939205.941`). Passing a negative number silently rejects valid live tokens. Constructor validation in `PyJWTVerifier` must explicitly reject `bool`, non-finite floats, negative numbers, and values above the ceiling.
3. **`PyJWKSet` is unsafe as an unvalidated constructor input.** `PyJWKSet` silently drops non-dict and malformed entries and silently loads 1024-bit RSA keys, EC keys, symmetric `oct` (HMAC) keys, and `RSAPrivateKey` objects containing private component `d`.
4. **Sequential verification can short-circuit cleanly on `jwt.InvalidSignatureError`.** Wrong-key mismatches raise `InvalidSignatureError` exclusively; wrong `alg`, malformed tokens, expired tokens, wrong `iss`, and wrong `aud` all raise other `PyJWTError` subclasses, so a multi-key loop advances only on `InvalidSignatureError` and stops immediately on every other error.
5. **Verification cost at reference scale (`150,000` calls/day, `20` calls/s peak).** One RSA-2048 verification costs `118.8 us` (`244.2 us` for RSA-4096). A sequential scan of `N=8` RSA-2048 keys on a forged token costs `889.5 us` (`1.78%` of one core at 20 forged calls/s), whereas `kid`-keyed dictionary lookup costs `49.2 us` (0 RSA ops) on an unknown `kid` and `169.9 us` (1 RSA op) on a known `kid`, independent of `N`.
6. **Parsed RSA key equality spans PEM formats.** `cryptography`'s `RSAPublicKey.__eq__` compares key material directly (`SPKI == PKCS1` is `True`), allowing deduplication of repeated keys in a sequence after checking the raw count against the key ceiling.
