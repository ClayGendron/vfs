# Probe output: attested room members (`dev` at `4cfbc4a`)

Run on 2026-12-10 against `dev` (`4cfbc4a`) using `uv run python` in `.venv` (CPython 3.13.18, `mcp-types==2.3.0`).

## 1. `probes/probe_authority_and_errors.py`

Command: `timeout 30 uv run python agents/2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/probes/probe_authority_and_errors.py`

```text
=== 1. vfs.authority live state ===
Provenance args: ('edge', 'constructed', 'system')
PrincipalKind args: ('user', 'service', 'system', 'anonymous')
_DOORS: ('Authority.of', 'Authority.on_behalf_of', 'Authority.system', 'Authority.anonymous', 'authority_from_token')
_REBUILD_DOORS: ()
MAX_SUBJECTS: 64
MAX_PRINCIPAL_ID_LENGTH: 255
MAX_TOKEN_BYTES: 16384
Reserved constants: {'SYSTEM_NAME': 'system', 'ANONYMOUS_NAME': 'anon', 'EVERYONE_NAME': '*', 'GROUP_NAME_PREFIX': 'group:'}
authority_from_token signature: (claims: 'Mapping[str, object]') -> 'Authority | ResultError'
authority_from_token exported in vfs.__all__: True
Provenance exported in vfs.__all__: True
_DOOR occurrences in src/vfs/authority.py: 7 (expected 7)
Literal provenance= keyword args in authority.py: ['edge', 'constructed', 'constructed', 'system', 'constructed']

=== 2. _principal_id live behavior ===
  _principal_id('alice') -> OK (exact=True)
  _principal_id('member-7') -> OK (exact=True)
  _principal_id('bridge') -> OK (exact=True)
  _principal_id(str(len=255)) -> OK (exact=True)
  _principal_id(str(len=256)) -> None
  _principal_id('café') -> OK (exact=True)
  _principal_id('café') -> OK (exact=True)
  _principal_id('') -> None
  _principal_id('   ') -> None
  _principal_id(None) -> None
  _principal_id(42) -> None
  _principal_id('a\x00b') -> None
  _principal_id('a\ud800b') -> None
  _principal_id('system') -> None
  _principal_id('anon') -> None
  _principal_id('*') -> None
  _principal_id('group:') -> None
  _principal_id('group:eng') -> None

=== 3. ErrorKind & classified live state ===
  unauthenticated: value='vfs.unauthenticated', phrase='Unauthenticated', retry='never'
  permission_denied: value='vfs.permission_denied', phrase='Permission denied', retry='never'
  authority_budget: value='vfs.budget_exhausted.authority', phrase='Authority budget exceeded', retry='never'
  invalid: value='vfs.invalid', phrase='Invalid', retry='never'
  unavailable: value='vfs.unavailable', phrase='Unavailable', retry='transient'
  classified(permission_denied): kind='vfs.permission_denied', message='Permission denied', retryable=False
  classified(authority_budget): kind='vfs.budget_exhausted.authority', message='Authority budget exceeded', retryable=False
  classified(invalid_members): kind='vfs.invalid', message='Invalid: invalid attested members', retryable=False
  classified(unauthenticated): kind='vfs.unauthenticated', message='Unauthenticated', retryable=False
  classified(invalid_job_caller): kind='vfs.unavailable', message='Unavailable: invalid stored job caller', retryable=False

=== 4. Single vs multi-subject ownership & owner_key ===
  one.owner_subject: a owner_for: a
  two.owner_subject: None owner_for: None
  owner_key(two) == owner_key(two_reordered): True
  owner_key(one) != owner_key(two): True
```

## 2. `probes/probe_storage_and_versions.py`

Command: `timeout 30 uv run python agents/2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/probes/probe_storage_and_versions.py`

```text
=== Backend: SQLite DatabaseStorage (DatabaseStorage) ===
  room {a,b} read /shared.txt: True ['v1-shared']
  room {a,b} read /only_a.txt: False ['vfs.not_found']
  room {a,b} read /only_bridge.txt: False ['vfs.not_found']
  room {a,b} read /does_not_exist.txt: False ['vfs.not_found']
  room {a,b} ls /: ['/public', '/shared.txt']
  room {a,b,unseen-c} read /shared.txt: False ['vfs.not_found']
  room {a,b,unseen-c} read /public/readme.txt: True ['hello-everyone']
  created row owners: {'/rooms/one.txt': 'a', '/rooms/two.txt': None}
  versions after overwrite + identical rewrite: [{'version_number': 1, 'actor': 'bridge', 'provenance': 'constructed', 'source_identity': 'bridge', 'content': 'v1-shared', 'subjects': ['a', 'b']}]
  vfs_versions.provenance column type: String(length=16) (length=16)
  SQL round-trip with provenance='attested': attested

=== Backend: InMemoryStorage (InMemoryStorage) ===
  room {a,b} read /shared.txt: True ['v1-shared']
  room {a,b} read /only_a.txt: False ['vfs.not_found']
  room {a,b} read /only_bridge.txt: False ['vfs.not_found']
  room {a,b} read /does_not_exist.txt: False ['vfs.not_found']
  room {a,b} ls /: ['/public', '/shared.txt']
  room {a,b,unseen-c} read /shared.txt: False ['vfs.not_found']
  room {a,b,unseen-c} read /public/readme.txt: True ['hello-everyone']
  created row owners: {'/rooms/one.txt': 'a', '/rooms/two.txt': None}
  versions after overwrite + identical rewrite: [{'version_number': 1, 'actor': 'bridge', 'provenance': 'constructed', 'source_identity': 'bridge', 'content': 'v1-shared', 'subjects': ['a', 'b']}]
  vfs_versions.provenance column type: String(length=16) (length=16)
  SQL round-trip with provenance='attested': attested

=== Pydantic Version & EntryRow checks on dev@4cfbc4a ===
  EntryRow has provenance field: False
  Version.provenance annotation: typing.Optional[typing.Literal['edge', 'constructed', 'system']]
  Version accepts existing Provenance values ('edge', 'constructed', 'system', None): OK
  Version rejects 'attested' on dev@4cfbc4a as expected: Input should be 'edge', 'constructed' or 'system'
  vfs_versions.provenance SQLAlchemy type: String(length=16)
  vfs_edges.provenance SQLAlchemy type: String(length=16)
```

## 3. `probes/probe_attestation_and_mcp_types.py`

Command: `timeout 30 uv run python agents/2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/probes/probe_attestation_and_mcp_types.py`

```text
=== 1. Milestone 1.4 default_actor compatibility check ===
  direct service under default_actor: actor=bridge(service) subjects=('bridge',) actor_scopes=['read', 'vfs:attest-members'] provenance=edge subjects=={actor}=True
  user with scope under default_actor: actor=service:mcp(service) subjects=('alice',) actor_scopes=[]
  delegated same-id service: actor=bridge actor_scopes=[] subjects=={actor}=False

=== 2. Prototype authority_from_attestation eligibility & precedence ===
  valid ['b', 'a', 'a'] -> provenance=attested actor=Principal(sub='bridge', kind='service', scopes=frozenset({'vfs:attest-members', 'read'})) subjects=('a', 'b') source_identity=bridge subject_kinds=['user'] subject_scopes=[]
  All 9 ineligible caller classes returned permission_denied even on bad/oversize lists: OK

=== 3. Prototype authority_from_attestation list validation & budget ===
  65 duplicate 'a's -> vfs.budget_exhausted.authority, item visits=0 (checked before dedup/scan)
  64 duplicate 'a's -> admitted, subjects=('a',), owner_subject=a
  All 17 bad shapes returned identical 'vfs.invalid' ('Invalid: invalid attested members'): OK
  Unicode spelling preserved (NFC != NFD): ('café', 'café')

=== 4. mcp_types==2.3.0 params._meta & ErrorData checks ===
  tools/call                   -> meta type=dict, present=True, value=['a', 'b']
  tools/call (null meta key)   -> meta type=dict, present=True, value=None
  tools/list                   -> meta type=dict, present=True, value=['a', 'b']
  resources/list               -> meta type=dict, present=True, value=['a', 'b']
  resources/templates/list     -> meta type=dict, present=True, value=['a', 'b']
  resources/read               -> meta type=dict, present=True, value=['a', 'b']
  server/discover              -> meta type=dict, present=True, value=['a', 'b']
  initialize                   -> meta type=dict, present=True, value=['a', 'b']
  JSONRPCError(unauthenticated): {'code': -32602, 'message': 'Unauthenticated', 'data': {'kind': 'vfs.unauthenticated'}}
  JSONRPCError(permission_denied): {'code': -32602, 'message': 'Permission denied', 'data': {'kind': 'vfs.permission_denied'}}
  JSONRPCError(authority_budget): {'code': -32602, 'message': 'Authority budget exceeded', 'data': {'kind': 'vfs.budget_exhausted.authority'}}
  JSONRPCError(invalid_members): {'code': -32602, 'message': 'Invalid: invalid attested members', 'data': {'kind': 'vfs.invalid'}}
```
