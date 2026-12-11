# Authority

An `Authority` says who a call is made for and how that was proven. A `Principal` is one verified identity.

```python
from vfs import Authority, Principal
```

::: vfs.Authority

::: vfs.Principal

## From a Verified Token

A serving front checks a bearer token with a verifier, then passes the verifier's claims, and nothing else, to `authority_from_token`. The authority it returns names the token's `sub` as its one subject, the outer `act` object as its actor when there is one (or an optional `default_actor` service principal supplied by the serving front when a user token has no `act` claim), and `edge` as its provenance. A claim that names no lawful principal gives one `vfs.invalid` refusal; a failed proof is the verifier's one `vfs.unauthenticated` refusal, and the door is never called.

```python
from vfs import authority_from_token

verified = {
    "iss": "https://issuer.example",
    "aud": "https://files.example/mcp",
    "exp": 4000000000,
    "sub": "member-7",
}
authority = authority_from_token(verified)
assert authority.provenance == "edge"
assert authority.source_identity == "member-7"
```

The verifier is optional. It needs the `vfs-py[mcp]` extra, which brings PyJWT, and it lives in `vfs.mcp`:

```python
from vfs.mcp import PyJWTVerifier

verifier = PyJWTVerifier(
    issuer="https://issuer.example",
    audience="https://files.example/mcp",
    public_key=pem,
)
```

It accepts RS256 alone, with either one RSA public key (`public_key`) or up to 8 rotating keys (`public_keys` as an ordered sequence of PEM keys or a fail-closed `kid`-keyed mapping), each at least 2048 bits and parsed once. It requires `iss`, `exp` and `aud`, compares the issuer exactly, and admits an optional clock-skew `leeway` (default `0`, up to `300` seconds as an `int`, `float`, or `timedelta`). One issuer serves one principal space, because the signed `sub` is stored unchanged. A token longer than 16 KiB is refused before it is parsed. It makes no network request.

::: vfs.authority_from_token

## From Room Attestation

A directly authenticated HTTP service carrying the exact OAuth scope `vfs:attest-members` can vouch for the current members of a shared room on one request. `authority_from_attestation(service, members)` verifies all six service eligibility checks before inspecting `members`, bounds raw length against `MAX_SUBJECTS` (`64`) before deduplicating, refuses reserved identifiers and the service's own `sub`, and returns an `Authority` with `provenance="attested"`, `actor=service.actor`, `source_identity=service.source_identity`, and distinct `kind="user"` subjects.

```python
from vfs import authority_from_attestation, authority_from_token

service = authority_from_token(
    {
        "iss": "https://issuer.example",
        "aud": "https://files.example/mcp",
        "exp": 4000000000,
        "sub": "room-bridge",
        "kind": "service",
        "scope": "vfs:attest-members",
    }
)
room = authority_from_attestation(service, ["alice", "bob"])
assert room.provenance == "attested"
assert room.subject_names == ("alice", "bob")
assert room.actor.sub == "room-bridge"
```

::: vfs.authority_from_attestation

## Field Types

These are the types of some of the fields above.

```python
from vfs import Narrowing, PrincipalKind, Provenance
```

::: vfs.PrincipalKind

::: vfs.Provenance

::: vfs.Narrowing
