<!--
DIÁTAXIS TYPE: Reference (information-oriented)
THE RULE: Austere, neutral, complete. Describe the machinery; do not instruct
or explain. Structure MIRRORS the code. Accuracy is the whole job.
-->

# Authority and Principal

Module `vfs.authority`. Both types are re-exported from `vfs`.

```python
from vfs import Authority, Principal
```

## Constants

| Name | Value | Meaning |
|---|---|---|
| `SYSTEM_NAME` | `"system"` | reserved `sub` of the system principal |
| `ANONYMOUS_NAME` | `"anon"` | reserved `sub` of the anonymous principal |
| `MAX_SUBJECTS` | `64` | upper bound on a subject set |
| `ATTEST_MEMBERS_SCOPE` | `"vfs:attest-members"` | OAuth scope allowing a direct HTTP service to attest room members |

## Types

`PrincipalKind` is `Literal["user", "service", "system", "anonymous"]`.

`Provenance` is `Literal["edge", "constructed", "attested", "system"]`.

`Narrowing` is an `Enum` with one member, `Narrowing.NONE`.

## `Principal`

A frozen, hashable dataclass.

| Field | Type | Default |
|---|---|---|
| `sub` | `str` | required |
| `kind` | `PrincipalKind` | `"user"` |
| `scopes` | `frozenset[str]` | empty |

Properties: `is_system` (kind is `system`), `is_anonymous` (kind is `anonymous`).

Construction raises `ValueError` when:

| Condition | Message |
|---|---|
| `sub` is empty or whitespace | `a principal needs a non-empty sub` |
| `sub` is a reserved name with any other kind, or the kind is `system` or `anonymous` with any other `sub` | `the names ['anon', 'system'] are reserved for their own principal kinds, which take no other` |

## `Authority`

A frozen, hashable dataclass. Equality and hashing are by value; subject order does not matter.

| Field | Type | Default |
|---|---|---|
| `subjects` | `frozenset[Principal]` | required |
| `actor` | `Principal` | required |
| `provenance` | `Provenance` | required |
| `narrowing` | `Narrowing` | `Narrowing.NONE` |
| `source_identity` | `str \| None` | `None` |

### Construction

The constructor is not for callers. Its keyword-only parameter `door` takes a token private to `vfs.authority`, which only the doors pass. Each of these raises `TypeError`, whatever fields it passes:

| Call | Raises |
|---|---|
| `Authority(...)` | `TypeError` naming every door |
| `dataclasses.replace(authority, ...)`, and from Python 3.13 `copy.replace(authority, ...)` | `TypeError` naming every door |
| a class statement that names `Authority` as a base | `TypeError` naming every door, when the class is defined, unless a base listed before `Authority` has an `__init_subclass__` that does not call `super()` |

The token guards against a mistake, not against code that sets out to forge an authority; [Where the trust boundary is](../explanation/identity-is-a-value.md#where-the-trust-boundary-is) names the ways that remain. The token is checked before the rules below. `copy.copy`, `copy.deepcopy` and `pickle` return an equal authority.

```python
from vfs import Authority, Principal

alice = Principal("alice")
try:
    Authority(subjects=frozenset({alice}), actor=alice, provenance="edge")
except TypeError as refusal:
    assert "Authority.of" in str(refusal)
else:
    raise AssertionError("a bare constructor call built an authority")
```

### Doors

| Door | Signature | Result |
|---|---|---|
| `Authority.of` | `(principal, *, source_identity=None)` | subjects `{principal}`, actor `principal`, provenance `constructed` |
| `Authority.on_behalf_of` | `(subjects, *, actor, source_identity=None)` | subjects `frozenset(subjects)`, actor `actor`, provenance `constructed` |
| `Authority.system` | `()` | subjects empty, actor `Principal("system", kind="system")`, provenance `system` |
| `Authority.anonymous` | `()` | subjects `{anon}`, actor `anon`, provenance `constructed`, where `anon` is `Principal("anon", kind="anonymous")` |
| `authority_from_token` | `(claims, *, default_actor=None)` | subjects `{sub}`, actor the outer `act` principal, `default_actor`, or the subject itself, provenance `edge`, `source_identity` the signed `sub`; or one `vfs.invalid` refusal |
| `authority_from_attestation` | `(service, members)` | subjects distinct `kind="user"` principals from `members`, actor `service.actor`, provenance `attested`, `source_identity` `service.source_identity`; or `vfs.permission_denied`, `vfs.budget_exhausted.authority`, or `vfs.invalid` |

### From a verified token

`authority_from_token(claims)` takes the claims a trusted verifier returned on success, and nothing else. It is the only door that sets provenance `edge`, and it returns a classified refusal rather than raising, because its input comes from a request.

| Claim | Becomes |
|---|---|
| `sub` | the one subject, unchanged, and `source_identity` |
| `kind` | the subject's kind: `user` (also when absent) or `service` |
| `scope` | the subject's scopes, split on single spaces, duplicates merged |
| `act` | the actor: its own `sub` and `kind`, with no scopes and no rights of its own; its `iss`, if present, must equal the top-level `iss` |
| `groups`, `name`, `provenance`, nested `act`, anything else | ignored; group membership comes from the mount's own membership rows |

A `sub` or `act.sub` that is not a nonblank string of at most 255 characters, holds a NUL or an unpaired surrogate, or names `system`, `anon`, `*` or a `group:` name; a `kind` other than `user` or `service`; a `scope` longer than 16 KiB or outside the space-delimited grammar; or an `act` that is not an object: each gives the same `vfs.invalid` refusal, which names no claim value.

```python
from vfs import Authority, authority_from_token
from vfs.results import ErrorKind

verified = {"iss": "https://issuer.example", "aud": "https://files.example/mcp", "exp": 4000000000, "sub": "member-7"}
delegated = authority_from_token({**verified, "act": {"sub": "worker", "kind": "service"}})
assert isinstance(delegated, Authority)
assert delegated.subject_names == ("member-7",) and delegated.actor.sub == "worker"
assert delegated.provenance == "edge"
assert authority_from_token({**verified, "sub": "system"}).kind == ErrorKind.invalid
```

### From room attestation

`authority_from_attestation(service, members)` is the only door that sets provenance `attested`. Before inspecting `members`, it requires `service` to be an `Authority` with `provenance == "edge"`, `actor.kind == "service"`, `subjects == frozenset({service.actor})`, `source_identity == service.actor.sub`, and `ATTEST_MEMBERS_SCOPE in service.actor.scopes`; any failure returns `vfs.permission_denied`. It then checks `isinstance(members, list)` and `len(members) >= 1` (`vfs.invalid`), checks `len(members) <= MAX_SUBJECTS` before scanning or deduplicating (`vfs.budget_exhausted.authority`), and validates every identifier while refusing reserved names and `service.actor.sub` (`vfs.invalid`).

```python
from vfs import Authority, authority_from_attestation, authority_from_token
from vfs.results import ErrorKind

svc = authority_from_token(
    {
        "iss": "https://issuer.example",
        "aud": "https://files.example/mcp",
        "exp": 4000000000,
        "sub": "room-bridge",
        "kind": "service",
        "scope": "vfs:attest-members",
    }
)
assert isinstance(svc, Authority)
room = authority_from_attestation(svc, ["alice", "bob", "alice"])
assert isinstance(room, Authority)
assert room.provenance == "attested"
assert room.subject_names == ("alice", "bob")
assert authority_from_attestation(svc, []).kind == ErrorKind.invalid
```

The verifier that produces the claims is optional and lives in `vfs.mcp`, behind the `vfs-py[mcp]` extra: `PyJWTVerifier(issuer=..., audience=..., public_key=...)` (or `public_keys=[...]` / `public_keys={"kid": ...}`, with optional `leeway=`) checks an RS256 signature with up to 8 configured RSA keys and returns the claims or one `vfs.unauthenticated` refusal.

### Rules

Checked whenever a door builds an authority. Each raises `ValueError`.

| Rule | Message |
|---|---|
| no subject has kind `system` | `the system principal is never a subject` |
| subjects non-empty unless the actor is system | `a subject set is non-empty unless the actor is the system principal` |
| a system actor has no subjects | `the system actor acts for no subject` |
| at most `MAX_SUBJECTS` subjects | `a subject set holds at most 64 principals, got N` |
| provenance is `system` if and only if the actor is system | `the system provenance belongs to the system actor and to nothing else` |
| an anonymous principal appears only as the sole subject and the actor | `the anonymous principal is only ever the sole subject and the actor of Authority.anonymous()` |

### Properties

| Property | Type | Value |
|---|---|---|
| `is_system` | `bool` | the actor's kind is `system` |
| `is_anonymous` | `bool` | the actor's kind is `anonymous` |
| `subject_names` | `tuple[str, ...]` | every subject's `sub`, sorted |
| `owner_subject` | `str \| None` | the sole subject's `sub` when there is exactly one subject and the authority is not anonymous; otherwise `None` |

## `owner_for`

<!-- skip: next -->
```python
owner_for(authority: Authority | None, declared: str | None = None) -> str | None
```

The `owner_id` a new row takes.

| `authority` | Returns |
|---|---|
| `None` | `None` |
| system actor | `declared` |
| one subject, not anonymous | that subject's `sub`; `declared` is ignored |
| a set of two or more | `None` |
| anonymous | `None` |

## Where the value is consumed

Every verb on `AsyncVirtualFileSystem`, on its synchronous face `VirtualFileSystem`, and every method on the storage protocol accepts `authority: Authority | None`. The router fills a `None` before dispatch: the call's own value, else the filesystem's `default_authority`, else `Authority.anonymous()`. A value of any other type is refused with the error kind `vfs.invalid` and the message `<op> authority must be an Authority, got <type>`.

Mount administration (`add_mount`, `remove_mount`, `locate`, and the bind-site probes) runs as `Authority.system()` regardless of the caller or the default.

## Version attribution

`vfs.models.Version` carries `actor: str | None`, `subjects: tuple[str, ...]`, `provenance: Provenance | None`, and `source_identity: str | None`. `Version.create` fills all four from an authority. In the schema (format version 13) the versions table holds the columns `actor`, `provenance`, and `source_identity`; the `version_subjects` table holds one row per `(entry_id, version_number, principal_id)`. No verb writes version rows in the current release.
