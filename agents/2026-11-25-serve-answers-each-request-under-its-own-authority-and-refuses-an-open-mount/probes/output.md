# Probes for `serve()` core (Milestone 1.4)

Executed on 2026-12-10 against `dev` at `4cfbc4a` (branch `specs/policy-part-1-and-mcp-serving`) using `uv run python` in the project `.venv` (Python 3.13.18, `mcp-types==2.3.0`, `pyjwt==2.15.1`, SQLite in-memory via `aiosqlite`).

## 1. `probes/probe_authority_and_mcp_types.py`

Verified live `src/vfs/authority.py`, `src/vfs/mcp/auth.py`, and `mcp_types==2.3.0` wire serialization across all five revisions in `KNOWN_PROTOCOL_VERSIONS`:

```text
=== 1. authority_from_token on dev@4cfbc4a ===
plain user: Authority(subjects=frozenset({Principal(sub='alice', kind='user', scopes=frozenset())}), actor=Principal(sub='alice', kind='user', scopes=frozenset()), provenance='edge', narrowing=<Narrowing.NONE: 'none'>, source_identity='alice')
  actor == sole subject: True provenance: edge
plain service: Authority(subjects=frozenset({Principal(sub='room-bot', kind='service', scopes=frozenset({'vfs:attest-members'}))}), actor=Principal(sub='room-bot', kind='service', scopes=frozenset({'vfs:attest-members'})), provenance='edge', narrowing=<Narrowing.NONE: 'none'>, source_identity='room-bot')
act(kind=service): Authority(subjects=frozenset({Principal(sub='alice', kind='user', scopes=frozenset())}), actor=Principal(sub='agent-1', kind='service', scopes=frozenset()), provenance='edge', narrowing=<Narrowing.NONE: 'none'>, source_identity='alice')
act(no kind): Authority(subjects=frozenset({Principal(sub='alice', kind='user', scopes=frozenset())}), actor=Principal(sub='agent-1', kind='user', scopes=frozenset()), provenance='edge', narrowing=<Narrowing.NONE: 'none'>, source_identity='alice')
user + client_id (ignored today): Authority(subjects=frozenset({Principal(sub='alice', kind='user', scopes=frozenset())}), actor=Principal(sub='alice', kind='user', scopes=frozenset()), provenance='edge', narrowing=<Narrowing.NONE: 'none'>, source_identity='alice')
  _principal_id('https://claude.ai/oauth/client'): 'https://claude.ai/oauth/client'
  _principal_id('service:mcp'): 'service:mcp'
  _principal_id('system'): None
  _principal_id('anon'): None
  _principal_id('*'): None
  _principal_id('group:eng'): None
  _principal_id('a' * 255) len: 255
  _principal_id('a' * 256): None

=== 2. Authority.on_behalf_of vs Authority.anonymous invariants ===
on_behalf_of provenance: constructed owner_subject: alice
on_behalf_of(anon) refused: the anonymous principal is only ever the sole subject and the actor of Authority.anonymous()

=== 3. PyJWTVerifier + TokenVerifier protocol ===
isinstance(verifier, TokenVerifier): True
verified claims keys: ['aud', 'client_id', 'exp', 'iss', 'sub']

=== 4. mcp_types 2.3.0 resource & list serialization across all 5 revisions ===
KNOWN_PROTOCOL_VERSIONS: ('2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25', '2026-07-28')

Method tools/list: raw keys = ['cacheScope', 'resultType', 'tools', 'ttlMs']
  2024-11-05: keys=['tools'] ttlMs=None cacheScope=None resultType=None
  2025-03-26: keys=['tools'] ttlMs=None cacheScope=None resultType=None
  2025-06-18: keys=['tools'] ttlMs=None cacheScope=None resultType=None
  2025-11-25: keys=['tools'] ttlMs=None cacheScope=None resultType=None
  2026-07-28: keys=['cacheScope', 'resultType', 'tools', 'ttlMs'] ttlMs=0 cacheScope='private' resultType='complete'

Method resources/list: raw keys = ['cacheScope', 'resources', 'resultType', 'ttlMs']
  2024-11-05: keys=['resources'] ttlMs=None cacheScope=None resultType=None
  2025-03-26: keys=['resources'] ttlMs=None cacheScope=None resultType=None
  2025-06-18: keys=['resources'] ttlMs=None cacheScope=None resultType=None
  2025-11-25: keys=['resources'] ttlMs=None cacheScope=None resultType=None
  2026-07-28: keys=['cacheScope', 'resources', 'resultType', 'ttlMs'] ttlMs=0 cacheScope='private' resultType='complete'

Method resources/templates/list: raw keys = ['cacheScope', 'resourceTemplates', 'resultType', 'ttlMs']
  2024-11-05: keys=['resourceTemplates'] ttlMs=None cacheScope=None resultType=None
  2025-03-26: keys=['resourceTemplates'] ttlMs=None cacheScope=None resultType=None
  2025-06-18: keys=['resourceTemplates'] ttlMs=None cacheScope=None resultType=None
  2025-11-25: keys=['resourceTemplates'] ttlMs=None cacheScope=None resultType=None
  2026-07-28: keys=['cacheScope', 'resourceTemplates', 'resultType', 'ttlMs'] ttlMs=0 cacheScope='private' resultType='complete'

Method resources/read (text): raw keys = ['cacheScope', 'contents', 'resultType', 'ttlMs']
  2024-11-05: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-03-26: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-06-18: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-11-25: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2026-07-28: keys=['cacheScope', 'contents', 'resultType', 'ttlMs'] ttlMs=0 cacheScope='private' resultType='complete'

Method resources/read (empty text, no mime): raw keys = ['cacheScope', 'contents', 'resultType', 'ttlMs']
  2024-11-05: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-03-26: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-06-18: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-11-25: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2026-07-28: keys=['cacheScope', 'contents', 'resultType', 'ttlMs'] ttlMs=0 cacheScope='private' resultType='complete'

Method resources/read (blob): raw keys = ['cacheScope', 'contents', 'resultType', 'ttlMs']
  2024-11-05: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-03-26: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-06-18: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2025-11-25: keys=['contents'] ttlMs=None cacheScope=None resultType=None
  2026-07-28: keys=['cacheScope', 'contents', 'resultType', 'ttlMs'] ttlMs=0 cacheScope='private' resultType='complete'
```

Key findings:
- `authority_from_token` is the sole constructor site in `src/vfs` permitted to mint `provenance="edge"` (`tests/base/test_authority.py:401-414`), whereas `Authority.on_behalf_of` always mints `provenance="constructed"`.
- Today `authority_from_token` ignores `client_id` and makes a user subject its own actor when `act` is absent. Extending `authority_from_token` with an optional keyword-only `default_actor: Principal | None = None` lets `serve()` satisfy rulings 35 and 71 while keeping `provenance="edge"` for HTTP bearer tokens and preserving `subjects == {actor}` for direct `kind="service"` tokens (required by Milestone 1.7b attestation).
- `_principal_id` admits URL-form OAuth `client_id` strings (`"https://claude.ai/oauth/client"`) and `"service:mcp"`, while rejecting `"system"`, `"anon"`, `"*"`, `"group:..."`, and strings longer than `MAX_PRINCIPAL_ID_LENGTH` (`255`).
- `Authority.on_behalf_of` refuses pairing `Authority.anonymous()` with another actor (`src/vfs/authority.py:206-209`).
- `mcp_types.methods.serialize_server_result` emits `ttlMs=0`, `cacheScope="private"`, and `resultType="complete"` on `2026-07-28` and automatically strips all three on `2024-11-05`, `2025-03-26`, `2025-06-18`, and `2025-11-25`.

## 2. `probes/probe_open_postures.py`

Executed against live `DatabaseStorage` on SQLite in-memory:

```text
WRITING_POSTURES: ('add', 'contribute', 'read_write')
open_postures found: [('/contrib', 'contribute'), ('/nested', 'add'), ('/rw', 'read_write')]
Total SQL statements: 2 SELECT statements: 1
  SQL 1: BEGIN
  SQL 2: SELECT vfs_grants.path_prefix, vfs_grants.level 
FROM vfs_grants 
WHERE vfs_grants.principal_id = ? AND vfs_grants.level IN (?, ?, ?) ORDER BY vfs_grants.path_prefix
SQLite EXPLAIN QUERY PLAN: [(4, 0, 18, 'SEARCH vfs_grants USING INDEX sqlite_autoindex_vfs_grants_1 (principal_id=?)')]
fresh default DatabaseStorage open_postures: [('/', 'read_write')]
fresh posture='read' DatabaseStorage open_postures: []
anon write at / (read): False [<ErrorKind.unauthenticated: 'vfs.unauthenticated'>]
anon write at /nested (add): True
alice write at /private (named grant): True
```

Key findings:
- After provisioning (`ensure_ready()`), `open_postures()` executes exactly 1 `SELECT` (plus SQLAlchemy's `BEGIN`) with zero body reads and zero mutations.
- SQLite plans the query as an index range scan on `uq_vfs_grants_key (principal_id, path_prefix)` with zero sort step (`ORDER BY path_prefix` matches the composite index order).
- Named grants (`alice`) and group grants (`group:eng`) at `read_write` are never returned; only `principal_id = '*'` rows in `('add', 'contribute', 'read_write')` are returned.

## 3. `probes/probe_read_bounded.py`

Executed against live `DatabaseStorage` on SQLite in-memory:

```text
=== UTF-8 multibyte 'éé' (4 bytes) ===
  budget=3: success=False content=None errors=[(<ErrorKind.budget_exhausted: 'vfs.budget_exhausted'>, {'size_bytes': 4, 'budget': 3})]
  budget=4: success=True content='éé' errors=[]
  budget=5: success=True content='éé' errors=[]

=== Binary b'\xfb\xff!.' (4 bytes) ===
  budget=3: success=False b64=None errors=[(<ErrorKind.budget_exhausted: 'vfs.budget_exhausted'>, {'size_bytes': 4, 'budget': 3})]
  budget=4: success=True b64='+/8hLg==' errors=[]
  budget=5: success=True b64='+/8hLg==' errors=[]

=== Empty text & empty bytes ===
  /empty.txt budget=0: success=True source=text content='' data=None
  /empty.bin budget=0: success=True source=bytes content=None data=b''

=== TOCTOU race: stat sees 2B 'é', replaced by 16B 'é'*8 before read_bounded(4) ===
  stat size_bytes: 2
  after replace, read_bounded(4): False [(<ErrorKind.budget_exhausted: 'vfs.budget_exhausted'>, {'size_bytes': 16, 'budget': 4})]

=== Corrupt stored size_bytes (claims 2, actual body is 16 bytes) ===
  corrupt size_bytes=2, actual=16, budget=4: False [(<ErrorKind.unavailable: 'vfs.unavailable'>, 'Unavailable: resource body unavailable within byte budget')]

=== Bytes file with text rendering: selects only vfs_blobs.data, never vfs_content ===
  bytes-with-rendering: True data: b'ABCD' content: None
  any SQL touched vfs_content: False
  body SQL: ['SELECT vfs_blobs.data AS body \nFROM vfs_blobs \nWHERE vfs_blobs.entry_id = ? AND length(vfs_blobs.data) <= ?']

=== Rights & visibility checks ===
  missing (alice): success=False errors=[(<ErrorKind.not_found: 'vfs.not_found'>, 'Not found')]
  hidden (bob): success=False errors=[(<ErrorKind.not_found: 'vfs.not_found'>, 'Not found')]
  list-only bare (bob): success=False errors=[(<ErrorKind.permission_denied: 'vfs.permission_denied'>, 'Permission denied')]
  directory (alice): success=False errors=[(<ErrorKind.wrong_kind: 'vfs.wrong_kind'>, 'Wrong kind: directory')]
```

Key findings:
- `length(CAST(content AS BLOB)) <= :budget` enforces exact UTF-8 byte length on SQLite (`'éé'` is 2 chars / 4 bytes: refused at 3, admitted at 4 and 5).
- `length(data) <= :budget` enforces exact byte length on `vfs_blobs.data`, and standard padded base64 encodes `b"\xfb\xff!."` to `"+/8hLg=="`.
- Empty text `""` and empty bytes `b""` succeed at `budget=0`.
- When `size_bytes` grows between `stat` and `read_bounded`, the second snapshot catches it with `vfs.budget_exhausted` (`size_bytes=16, budget=4`) and fetches zero body bytes.
- When stored `size_bytes` is corrupt (claims 2 while actual body is 16 UTF-8 bytes), the SQL `length(CAST(content AS BLOB)) <= 4` predicate returns zero rows so zero oversize bytes cross the driver, producing `vfs.unavailable`.
- For a bytes-sourced row that also has a text rendering in `vfs_content`, `read_bounded` queries `vfs_blobs` alone and never touches `vfs_content`.

## 4. `probes/probe_router_and_paging.py`

Executed against live `AsyncVirtualFileSystem` at `4cfbc4a`:

```text
mounts: [('/', 'DatabaseStorage', PermissionMap(default='read_write', overrides=()), frozenset())]
DB caps count: 25 missing from ALL_OPS: ['exec']
AGENT_OPS count: 22 AGENT_OPS & DB caps count: 21
Generic floor (without search) AGENT_OPS count: 20
_default_authority attr exists: True value: None
RENDER_CHARACTER_BUDGET: 32768
deny_ops=('read',): ValueError: deny_ops may not mask read-family ops: read
deny_ops=('stat',): ValueError: deny_ops may not mask read-family ops: stat
deny_ops=('write',): allowed
mkedge provenance default: system
ls(limit=2): 2 next_after: /f1.txt
ls(after=..., limit=2): ['/f2.txt', '/f3.txt'] next_after: /f3.txt
tree(limit=2): 2 next_after: /f1.txt
glob(limit=2): 2 next_after: /f1.txt
glob(max_count=2): 2 next_after: None
glob(max_count=2, limit=2): False [(<ErrorKind.invalid: 'vfs.invalid'>, 'Invalid: glob takes a page (after and limit) or max_count, not both')]
InMemoryStorage caps count: 25 has grants: True
InMemoryStorage traits: {'version_encoding': 'per_entry64', 'arbitration': 'upsert', 'grep_tier': 'indexed', 'grep_staleness': 'overlay', 'search_signals': 'hybrid', 'search_staleness': 'overlay', 'listing_cursor': 'keyset', 'vid': 'entry_version', 'read_check': 'content_hash', 'read_range': 'engine', 'atomic_unit': 'call', 'replay': 'keyed'}
after close(): mounts() = () capabilities() = frozenset()
```

Key findings:
- On `dev@4cfbc4a`, `AGENT_OPS & DatabaseStorage.capabilities()` has **21** verbs (all 22 `AGENT_OPS` except `exec`); the generic dialect floor (`vector_distance == "none"`, withholding `search`) has **20** verbs; and a storage that declares `exec` adds it to **22**.
- `deny_ops` rejects masking read-family ops (`read`, `stat`) at mount configuration (`ValueError`), whereas a custom `StorageBackend` plugin can still omit `"read"` from its declared `capabilities()`.
- `glob(max_count=..., limit=...)` is refused with `vfs.invalid` (`"Invalid: glob takes a page (after and limit) or max_count, not both"`), so the wire listing limit must never be injected when `max_count` is supplied.
- `InMemoryStorage` subclasses `SQLiteStorage -> DatabaseStorage` and therefore inherits both `open_postures()` and `read_bounded()` automatically.
- `AsyncVirtualFileSystem` stores `self._default_authority` (`src/vfs/base.py:335`) and empties `self._mounts` on `close()` (`mounts() == ()`).
