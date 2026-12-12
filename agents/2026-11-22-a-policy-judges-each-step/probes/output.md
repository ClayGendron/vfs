# Probe outputs on `dev` at `4cfbc4a`

Executed on 2026-12-10 against `dev` at commit `4cfbc4a` using `uv run python` (and `uv run --group docs python` for the docs export probe).

## 1. Route census and Choice 19 mount-narrowing prototype (`routes_and_narrowing.py`)

Command: `timeout 30 uv run python agents/2026-11-22-a-policy-judges-each-step/probes/routes_and_narrowing.py`

```text
=== 1. ROUTE CENSUS ON dev@4cfbc4a ===
ALL_OPS (26): ['read', 'write', 'edit', 'delete', 'restore', 'destroy', 'stat', 'mkdir', 'mkedge', 'rmedge', 'move', 'copy', 'chmod', 'ls', 'tree', 'glob', 'grep', 'search', 'traverse', 'exec', 'grant', 'revoke', 'grants', 'set_posture', 'add_member', 'remove_member']
MUTATING_OPS (11): ['chmod', 'copy', 'delete', 'destroy', 'edit', 'mkdir', 'mkedge', 'move', 'restore', 'rmedge', 'write']
WRITE_GATED_OPS (16): ['add_member', 'chmod', 'copy', 'delete', 'destroy', 'edit', 'grant', 'mkdir', 'mkedge', 'move', 'remove_member', 'restore', 'revoke', 'rmedge', 'set_posture', 'write']
KEYED_OPS (11): ['copy', 'delete', 'edit', 'grant', 'mkdir', 'mkedge', 'move', 'restore', 'revoke', 'rmedge', 'write']
  AsyncVirtualFileSystem._route_single: line 2135
  AsyncVirtualFileSystem._dispatch_grouped_paths: line 2200
  AsyncVirtualFileSystem._route_grant: line 2266
  AsyncVirtualFileSystem._route_fanout: line 2292
  AsyncVirtualFileSystem._route_two_path: line 2616
  AsyncVirtualFileSystem._route_entry_batch: line 2749
  AsyncVirtualFileSystem._route_edge_batch: line 2832
  AsyncVirtualFileSystem._gate_params: line 2996
  AsyncVirtualFileSystem._gate_entry: line 3017
  AsyncVirtualFileSystem._dispatch_entry: line 3094
  AsyncVirtualFileSystem._dispatch_read: line 3105
  AsyncVirtualFileSystem.cli: line 1916
  AsyncVirtualFileSystem.exec: line 1936
  AsyncVirtualFileSystem.glob: line 1607
  AsyncVirtualFileSystem.grep: line 1702
  AsyncVirtualFileSystem.search: line 1798

Verb -> route helper:
  read           (line  873) -> ['_route_single']
  write          (line 1013) -> ['_route_entry_batch']
  edit           (line 1141) -> ['_route_single']
  delete         (line 1213) -> ['_route_single']
  restore        (line 1274) -> ['_route_single']
  destroy        (line 1321) -> ['_route_single']
  stat           (line  907) -> ['_route_single']
  mkdir          (line 1363) -> ['_route_single']
  mkedge         (line 1400) -> ['_route_edge_batch']
  rmedge         (line 1448) -> ['_route_edge_batch']
  move           (line 1491) -> ['_route_pairs']
  copy           (line 1540) -> ['_route_pairs']
  chmod          (line 1567) -> ['_route_single']
  ls             (line  930) -> ['_route_single']
  tree           (line  971) -> ['_route_single']
  glob           (line 1607) -> ['_route_fanout']
  grep           (line 1702) -> ['_route_fanout']
  search         (line 1798) -> ['_route_fanout']
  traverse       (line 1866) -> ['_route_single']
  exec           (line 1936) -> ['_route_single']
  grant          (line 1996) -> ['_route_grant']
  revoke         (line 2028) -> ['_route_grant']
  grants         (line 2050) -> ['_route_grant']
  set_posture    (line 2061) -> ['_route_grant']
  add_member     (line 2079) -> ['_route_grant']
  remove_member  (line 2100) -> ['_route_grant']

chain.py calls .stat/.read on router: False

=== 2. CHOICE 19 MULTI-MOUNT NARROWING PROTOTYPE ===
  write interleaved: rows_match=True, errors_match=True, narrowed_paths=['/a/w1.txt', '/a/w2.txt']
  write reverse-order: rows_match=True, errors_match=True
  edit+if_vids: rows_match=True, errors_match=True, narrowed_vids=['/a/f1.txt']
  chmod: rows_match=True, errors_match=True
  move: rows_match=True, errors_match=True
  mkedge: rows_match=True, errors_match=True
  3-mount caller-order preserved: ['/a/1', '/c/1', '/a/2', '/c/2']
```

Key findings:
- Exactly 7 routing call sites cover all 26 verbs on `dev@4cfbc4a` (the former 8th site for chained `glob`/`grep` over `observations` no longer exists because `observations` chaining was replaced by `paths=` roots and `src/vfs/chain.py` makes no public router call).
- Choice 19 mount narrowing produces exact row-path and error-order parity with no-policy dispatch across `write` (interleaved and reverse mount order), `edit` (with `if_vids` narrowed to kept mounts), `chmod`, `move`, and `mkedge`, while preserving caller order across 3 interleaved mounts and doing zero extra pass when all mounts pass `admits`.

## 2. Live PR #118 stored replay vs rights and gate ordering (`replay_and_rights_order.py`)

Command: `timeout 30 uv run python agents/2026-11-22-a-policy-judges-each-step/probes/replay_and_rights_order.py`

```text
=== 1. STORAGE REPLAY VS RIGHTS REVOCATION (non-owned file, move) ===
  first move: success=True, rows=1, sql=['SELECT', 'INSERT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'UPDATE', 'UPDATE', 'SELECT', 'UPDATE', 'UPDATE', 'SELECT', 'INSERT', 'SELECT', 'SELECT']
  resend after revoke (same key): success=True, rows=1, errors=['vfs.replayed'], sql=['SELECT']
  keyless move after revoke: success=False, errors=['vfs.not_found', 'vfs.not_found'], sql=['SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH', 'WITH', 'WITH', 'WITH', 'SELECT', 'WITH', 'SELECT', 'WITH', 'WITH', 'WITH', 'WITH', 'SELECT', 'WITH']

=== 2. CHANGED ARGS UNDER LIVE KEY AFTER REVOKE ===
  diff args same key after revoke: success=False, errors=[('vfs.invalid', 'Invalid: request_key was sent before with other arguments, and a key names one call')], sql=['SELECT']

=== 3. DIFFERENT CALLER WITH SAME KEY ===
  bob same key: success=False, errors=['vfs.not_found', 'vfs.not_found'], sql=['SELECT', 'INSERT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'WITH', 'WITH', 'WITH', 'WITH', 'WITH', 'SELECT', 'WITH', 'SELECT', 'WITH', 'WITH', 'WITH', 'WITH', 'SELECT', 'WITH']

=== 4. ROUTER GATE (READ-ONLY MAP) VS STORED REPLAY ===
  first write on /b: success=True, sql=['SELECT', 'INSERT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'SELECT', 'INSERT', 'INSERT', 'INSERT', 'UPDATE', 'INSERT', 'SELECT', 'SELECT']
  resend after /b set read-only: success=False, errors=['vfs.read_only'], sql=[]
  resend after /b reopened + grant revoked: success=True, errors=['vfs.replayed'], sql=['SELECT']

=== 5. REFUSED FIRST SEND STORES NOTHING; RESEND AFTER GRANT SUCCEEDS ===
  first send (no grant): success=False, errors=['vfs.permission_denied']
  second send (after grant): success=True, errors=[], rows=1

=== 6. WRITE PRELUDE REFUSAL (APPEND + EXECUTABLE) VS STORED REPLAY ===
  first append: success=True, rows=1
  resend append after revoke: success=True, errors=['vfs.replayed'], sql=['SELECT']

=== 7. KEYED WRITE WITH STALE IF_VID AFTER COMMIT (REPLAY WINS OVER STALE VID) ===
  resend with now-stale if_vid: success=True, errors=['vfs.replayed'], sql=['SELECT']
```

Key findings:
- On `dev@4cfbc4a` (with PR #118 merged), `DatabaseStorage._mutate` (`src/vfs/storage/backends/database/backend.py:1664-1666`) runs `ReplayStore.lookup` in a single read-only `SELECT` BEFORE opening a writer transaction and BEFORE checking rights or preconditions (`if_vid`).
- Revoking a caller's grant after a keyed call commits does NOT withdraw the stored receipt: the resend returns `success=True` with `vfs.replayed` in 1 `SELECT`. Changed arguments under a live key return `vfs.invalid` in 1 `SELECT` before rights. A different caller (`bob`) hashes to a different `request_id` and sees only its own rights refusal.
- Router-level gates (`_gate_params`, `_gate_entry` including read-only maps, `routed_vids`, `replay_refusal`) run BEFORE storage dispatch (`sql=[]`, `vfs.read_only`).

## 3. `scripts/docs_export.py` and `griffe` on `param()`-based step classes (`docs_export_steps.py`)

Command: `timeout 30 uv run --group docs python agents/2026-11-22-a-policy-judges-each-step/probes/docs_export_steps.py`

```text
=== 1. CHECK ALL TYPES REFERENCED BY 3A.2/3A.3 AGAINST vfs.__all__ ===
  vfs.__all__ count today: 81
  domain types missing from vfs.__all__: []

=== 2. GRIFFE + docs_export.py ON param()-BASED DATACLASSES ===

  [Step] kind=class sig='(*, authority: str, via: Line | None = None) -> None' bases=[]
    member verb           kind=attribute ann='str' val=None sig=None
    member authority      kind=attribute ann='str' val=None sig=None
    member via            kind=attribute ann='Line | None' val='None' sig=None
    member paths          kind=attribute ann='tuple[str, ...]' val='field(init=False)' sig=None
    member subtree        kind=attribute ann='bool' val='field(init=False)' sig=None
    member touches        kind=function  ann=None val=None sig='(path: str) -> bool'

  [EditStep] kind=class sig="(*, authority: str, via: Line | None = None, path: str | None = param('path', doc='the file to edit'), old: str | None = param('str', doc='text to find'), targets: tuple[str, ...] | None = _targets(), replace_all: bool = param('bool', nullable=False, default=False, doc='replace every match')) -> None" bases=['Mutation']
    member verb           kind=attribute ann='str' val="'edit'" sig=None
    member path           kind=attribute ann='str | None' val="param('path', doc='the file to edit')" sig=None
    member old            kind=attribute ann='str | None' val="param('str', doc='text to find')" sig=None
    member targets        kind=attribute ann='tuple[str, ...] | None' val='_targets()' sig=None
    member replace_all    kind=attribute ann='bool' val="param('bool', nullable=False, default=False, doc='replace every match')" sig=None

  [ChmodStep] kind=class sig="(*, authority: str, via: Line | None = None, path: str | None = param('path', doc='the file'), targets: tuple[str, ...] | None = _targets(), executable: bool = param('bool', required=True, nullable=False, doc='the bit')) -> None" bases=['Mutation']
    member verb           kind=attribute ann='str' val="'chmod'" sig=None
    member path           kind=attribute ann='str | None' val="param('path', doc='the file')" sig=None
    member targets        kind=attribute ann='tuple[str, ...] | None' val='_targets()' sig=None
    member executable     kind=attribute ann='bool' val="param('bool', required=True, nullable=False, doc='the bit')" sig=None

  [Decision] kind=class sig='(allowed: bool, reason: str | None = None) -> None' bases=[]
    member allowed        kind=attribute ann='bool' val=None sig=None
    member reason         kind=attribute ann='str | None' val='None' sig=None
    member allow          kind=function  ann=None val=None sig='() -> Decision'
    member deny           kind=function  ann=None val=None sig='(reason: str) -> Decision'

  [Policy] kind=class sig='(function: Callable[[Step], Awaitable[Decision]], name: str, timeout: float = 10.0, covers: frozenset[type[Step]] = frozenset()) -> None' bases=[]
    member function       kind=attribute ann='Callable[[Step], Awaitable[Decision]]' val=None sig=None
    member name           kind=attribute ann='str' val=None sig=None
    member timeout        kind=attribute ann='float' val='10.0' sig=None
    member covers         kind=attribute ann='frozenset[type[Step]]' val='frozenset()' sig=None

  [policy] kind=function sig='(fn: Callable[[Step], Awaitable[Decision]] | None = None, /, *, name: str | None = None, timeout: float = 10.0) -> Any' bases=[]

=== 3. CHECK REAL docs_export ON LIVE REPO TODAY ===
  live export succeeded: 81 names, 22 glossary terms
  largest API pages today: [('reference/python-api/results.md', 27), ('reference/python-api/storage.md', 9), ('reference/python-api/entry.md', 8), ('reference/python-api/authority.md', 6), ('reference/python-api/errors.md', 6)]
  Policy glossary entry types: []
  Step glossary entry types: []
```

Key findings:
- Every domain type referenced by step class annotations is already in `vfs.__all__` (0 missing types for `_check_signatures`).
- `reference/python-api/results.md` already holds 27 `:::` blocks on `dev@4cfbc4a`, so 29 blocks on `steps.md` (`Step`, `Mutation`, `Line`, and 26 step classes) sits right beside existing pages.
- Unmodified `scripts/docs_export.py` prints raw `param(...)`, `_targets()`, and `field(init=False)` expressions verbatim as both attribute `value` and synthesized `__init__` parameter defaults — even showing a default expression on required fields (`executable: bool = param('bool', required=True, ...)`). Extending `scripts/docs_export.py` to normalize `param(...)` / `_row_factory()` / `field(init=False)` expressions on step classes is necessary when 3A.3 exports the step classes to the public API reference.
