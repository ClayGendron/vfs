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

## Lawful Names

Every principal name that enters VFS passes one shared rule. A name must be a string of 1 to 255 characters, hold no refused character from the five classes below, and neither begin nor end with a plain space (`U+0020`). Admitted names are stored unchanged with no normalization, case folding, or trimming, and listings print them without principal-name escaping (table renderers still escape Markdown syntax and `versions` collapses runs of spaces).

| Class | Code points | Why |
|---|---|---|
| Controls | `U+0000` to `U+001F`, `U+007F` to `U+009F` | A NUL cannot be stored on Postgres. A newline, a tab, or an escape breaks a line or moves a cursor. |
| Surrogates | `U+D800` to `U+DFFF` | Neither driver can encode one, and a well-formed string holds none. |
| Line and paragraph separators | `U+2028`, `U+2029` | They end a line in many readers. |
| Spaces other than the plain space | `U+00A0`, `U+1680`, `U+2000` to `U+200A`, `U+202F`, `U+205F`, `U+3000` | Each prints as a gap that reads as a plain space or as nothing. |
| Characters that print as nothing | `U+00AD`, `U+034F`, `U+061C`, `U+115F` to `U+1160`, `U+17B4` to `U+17B5`, `U+180B` to `U+180F`, `U+200B` to `U+200F`, `U+202A` to `U+202E`, `U+2060` to `U+206F`, `U+3164`, `U+FE00` to `U+FE0F`, `U+FEFF`, `U+FFA0`, `U+FFF0` to `U+FFFB`, `U+1BCA0` to `U+1BCA3`, `U+1D173` to `U+1D17A`, `U+E0000` to `U+E0FFF` | Each is invisible. Inside a name it makes two names print alike. Alone it prints an empty cell. The right-to-left overrides are in this class. |

A database created by an earlier build may still hold rows with names this rule refuses. Run the query for your engine to find those rows across all six mount tables, then remove or replace them with SQL. On Postgres, set `search_path` to the mount's schema or qualify each table name.

```sql
-- SQLite
WITH RECURSIVE names(tbl, col, val) AS (
  SELECT 'vfs_entries', 'owner_id', owner_id
    FROM vfs_entries WHERE owner_id IS NOT NULL
  UNION
  SELECT 'vfs_versions', 'actor', actor
    FROM vfs_versions WHERE actor IS NOT NULL
  UNION
  SELECT 'vfs_versions', 'source_identity', source_identity
    FROM vfs_versions WHERE source_identity IS NOT NULL
  UNION
  SELECT 'vfs_version_subjects', 'principal_id', principal_id
    FROM vfs_version_subjects
  UNION
  SELECT 'vfs_grants', 'principal_id', principal_id
    FROM vfs_grants
  UNION
  SELECT 'vfs_grants', 'granted_by', granted_by
    FROM vfs_grants
  UNION
  SELECT 'vfs_memberships', 'principal_id', principal_id
    FROM vfs_memberships
  UNION
  SELECT 'vfs_memberships', 'group_id', group_id
    FROM vfs_memberships
  UNION
  SELECT 'vfs_memberships', 'granted_by', granted_by
    FROM vfs_memberships
  UNION
  SELECT 'vfs_principal_revisions', 'principal_id',
         principal_id
    FROM vfs_principal_revisions
),
chars(tbl, col, val, pos) AS (
  SELECT tbl, col, val, 1
    FROM names WHERE length(val) BETWEEN 1 AND 255
  UNION ALL
  SELECT tbl, col, val, pos + 1
    FROM chars WHERE pos < length(val)
),
bad_char(tbl, col, val) AS (
  SELECT DISTINCT tbl, col, val
    FROM chars
   WHERE unicode(substr(val, pos, 1)) BETWEEN 0 AND 31
      OR unicode(substr(val, pos, 1)) BETWEEN 127 AND 159
      OR unicode(substr(val, pos, 1)) BETWEEN 4447 AND 4448
      OR unicode(substr(val, pos, 1)) BETWEEN 6068 AND 6069
      OR unicode(substr(val, pos, 1)) BETWEEN 6155 AND 6159
      OR unicode(substr(val, pos, 1)) BETWEEN 8192 AND 8207
      OR unicode(substr(val, pos, 1)) BETWEEN 8232 AND 8239
      OR unicode(substr(val, pos, 1)) BETWEEN 8287 AND 8303
      OR unicode(substr(val, pos, 1)) BETWEEN 55296 AND 57343
      OR unicode(substr(val, pos, 1)) BETWEEN 65024 AND 65039
      OR unicode(substr(val, pos, 1)) BETWEEN 65520 AND 65531
      OR unicode(substr(val, pos, 1)) BETWEEN 113824 AND 113827
      OR unicode(substr(val, pos, 1)) BETWEEN 119155 AND 119162
      OR unicode(substr(val, pos, 1)) BETWEEN 917504 AND 921599
      OR unicode(substr(val, pos, 1)) IN (
           160, 173, 847, 1564, 5760,
           12288, 12644, 65279, 65440
         )
)
SELECT tbl, col, val
  FROM names
 WHERE instr(CAST(val AS BLOB), X'00') > 0
    OR length(val) = 0
    OR length(val) > 255
    OR substr(val, 1, 1) = ' '
    OR substr(val, length(val), 1) = ' '
UNION
SELECT tbl, col, val FROM bad_char;
```

```sql
-- Postgres
WITH names(tbl, col, val) AS (
  SELECT 'vfs_entries', 'owner_id', owner_id
    FROM vfs_entries WHERE owner_id IS NOT NULL
  UNION
  SELECT 'vfs_versions', 'actor', actor
    FROM vfs_versions WHERE actor IS NOT NULL
  UNION
  SELECT 'vfs_versions', 'source_identity', source_identity
    FROM vfs_versions WHERE source_identity IS NOT NULL
  UNION
  SELECT 'vfs_version_subjects', 'principal_id', principal_id
    FROM vfs_version_subjects
  UNION
  SELECT 'vfs_grants', 'principal_id', principal_id
    FROM vfs_grants
  UNION
  SELECT 'vfs_grants', 'granted_by', granted_by
    FROM vfs_grants
  UNION
  SELECT 'vfs_memberships', 'principal_id', principal_id
    FROM vfs_memberships
  UNION
  SELECT 'vfs_memberships', 'group_id', group_id
    FROM vfs_memberships
  UNION
  SELECT 'vfs_memberships', 'granted_by', granted_by
    FROM vfs_memberships
  UNION
  SELECT 'vfs_principal_revisions', 'principal_id',
         principal_id
    FROM vfs_principal_revisions
)
SELECT tbl, col, val
  FROM names
 WHERE length(val) = 0
    OR length(val) > 255
    OR left(val, 1) = ' '
    OR right(val, 1) = ' '
    OR EXISTS (
      SELECT 1
        FROM generate_series(1, length(val)) AS pos
       CROSS JOIN LATERAL (
         SELECT ascii(substr(val, pos, 1)) AS cp
       ) AS c
       WHERE cp BETWEEN 0 AND 31
          OR cp BETWEEN 127 AND 159
          OR cp BETWEEN 4447 AND 4448
          OR cp BETWEEN 6068 AND 6069
          OR cp BETWEEN 6155 AND 6159
          OR cp BETWEEN 8192 AND 8207
          OR cp BETWEEN 8232 AND 8239
          OR cp BETWEEN 8287 AND 8303
          OR cp BETWEEN 55296 AND 57343
          OR cp BETWEEN 65024 AND 65039
          OR cp BETWEEN 65520 AND 65531
          OR cp BETWEEN 113824 AND 113827
          OR cp BETWEEN 119155 AND 119162
          OR cp BETWEEN 917504 AND 921599
          OR cp IN (
               160, 173, 847, 1564, 5760,
               12288, 12644, 65279, 65440
             )
    );
```
