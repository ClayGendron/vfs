# Probe outputs (checked at `dev@4cfbc4a`)

Every probe script in `probes/` was run with `uv run python` inside `/home/antigravity/ClayGendron/vfs` on `2026-12-10` against `dev@4cfbc4a` (branch `specs/policy-part-1-and-mcp-serving`), with `mcp-types 2.3.0` installed in `.venv`.

## 1. `probes/audit_ops_and_params.py`

### Operation sets and tool counts on `dev@4cfbc4a`

- `ALL_OPS` (26): `add_member`, `chmod`, `copy`, `delete`, `destroy`, `edit`, `exec`, `glob`, `grant`, `grants`, `grep`, `ls`, `mkdir`, `mkedge`, `move`, `read`, `remove_member`, `restore`, `revoke`, `rmedge`, `search`, `set_posture`, `stat`, `traverse`, `tree`, `write`.
- `DEVELOPER_OPS` (4): `add_member`, `destroy`, `remove_member`, `set_posture`.
- `AGENT_OPS = ALL_OPS - DEVELOPER_OPS` (22): `chmod`, `copy`, `delete`, `edit`, `exec`, `glob`, `grant`, `grants`, `grep`, `ls`, `mkdir`, `mkedge`, `move`, `read`, `restore`, `revoke`, `rmedge`, `search`, `stat`, `traverse`, `tree`, `write`.
- `READ_OPS` (8): `glob`, `grep`, `ls`, `read`, `search`, `stat`, `traverse`, `tree`.
- `MUTATING_OPS` (11): `chmod`, `copy`, `delete`, `destroy`, `edit`, `mkdir`, `mkedge`, `move`, `restore`, `rmedge`, `write`.
- `MODE_OPS` (1): `chmod`.
- `EXEC_OPS` (1): `exec`.
- `GRANT_OPS` (6): `add_member`, `grant`, `grants`, `remove_member`, `revoke`, `set_posture`; `GRANT_WRITE_OPS` (5): all except `grants`.
- `WRITE_GATED_OPS` (16): `MUTATING_OPS | GRANT_WRITE_OPS`.
- `KEYED_OPS` (11): `copy`, `delete`, `edit`, `grant`, `mkdir`, `mkedge`, `move`, `restore`, `revoke`, `rmedge`, `write` (`chmod` is write-gated and not keyed).
- `FRONT_METHODS` (1): `cli`. `MANAGEMENT_METHODS` (7): `add_mount`, `close`, `install_extensions`, `locate`, `locate_edge`, `remove_mount`, `update_mount`.
- Missing from `src/vfs/ops.py` at `4cfbc4a`: `AGENT_OPS`, `DESTRUCTIVE_OPS`, `IDEMPOTENT_OPS`, `REPLAY` (all `False`).
- `DatabaseStorage.capabilities()` (SQLite & Postgres): 25 ops (all except `exec`).
  - `AGENT_OPS & DatabaseStorage.capabilities()` = **21** verbs at `/mcp/verbs` (`exec` absent).
  - Generic dialect floor (`vector_distance == "none"`, withholds `search`): **20** verbs at `/mcp/verbs` (`exec` and `search` absent).
  - Storage declaring `exec`: **22** verbs at `/mcp/verbs`.
  - `/mcp` (sole-tool list): **1** tool (`cli`).
- Open PR #129 (`a-files-history-is-complete-and-a-write-is-safe`, inspected read-only via `gh api`) adds `versions` (to `READ_OPS`) and `accept_body` (to `MUTATING_OPS` and `DEVELOPER_OPS`), plus `Replay`, `ReplayAnswer`, `ReplayShape`, `REPLAY`, and `IDEMPOTENT_OPS` to `src/vfs/ops.py` — raising `AGENT_OPS` from 22 to 23, `DatabaseStorage` verbs from 21 to 22, and generic-floor verbs from 20 to 21.

### `ParamKind` inventory across `AGENT_OPS` (all 19 kinds used)

| `ParamKind` | Count in `AGENT_OPS` | Parameters |
|---|---:|---|
| `path` | 27 | `chmod.path`, `copy.{src,dest}`, `delete.path`, `edit.path`, `exec.{path,cwd}`, `glob.after`, `grant.path`, `grants.path`, `ls.{path,after}`, `mkdir.path`, `mkedge.{source,target}`, `move.{src,dest}`, `read.path`, `restore.path`, `revoke.path`, `rmedge.{source,target}`, `stat.path`, `traverse.path`, `tree.{path,after}`, `write.path` |
| `str` | 17 | `edit.{old,new}`, `glob.{pattern,case_mode,kind}`, `grant.{principal,level}`, `grep.{pattern,case_mode,output_mode}`, `mkedge.{edge_type,provenance}`, `revoke.principal`, `rmedge.edge_type`, `search.query`, `traverse.method`, `write.content` |
| `bytes` | 2 | `exec.stdin`, `write.data` |
| `int` | 11 | `glob.{max_count,limit}`, `grep.{before_context,after_context,max_count}`, `ls.limit`, `search.limit`, `traverse.{depth,limit}`, `tree.{max_depth,limit}` |
| `bool` | 14 | `chmod.executable`, `delete.cascade`, `edit.replace_all`, `grep.{fixed_strings,word_regexp,invert_match,allow_scan}`, `mkdir.{parents,exist_ok}`, `traverse.minimal`, `write.{if_absent,append,parents,executable}` |
| `dict` | 1 | `exec.arguments` |
| `vid` | 5 | `{delete,edit,move,restore,write}.if_vid` |
| `vids` | 5 | `{delete,edit,move,restore,write}.if_vids` |
| `str_seq` | 17 | `exec.args`, `glob.{paths,ext,ext_not,globs_not}`, `grep.{paths,ext,ext_not,globs,globs_not}`, `search.{paths,ext,ext_not,globs,globs_not}`, `traverse.{edge_types,edge_types_not}` |
| `str_set` | 8 | `{glob,grep,ls,read,search,stat,traverse,tree}.columns` |
| `str_map` | 1 | `exec.env` |
| `path_seq` | 8 | `{chmod,delete,edit,ls,read,restore,stat,traverse}.paths` |
| `entries` | 1 | `write.entries` |
| `edits` | 1 | `edit.edits` |
| `pairs` | 2 | `copy.copies`, `move.moves` |
| `edges` | 2 | `mkedge.edges`, `rmedge.edges` |
| `authority` | 22 | `<op>.authority` on every op (withheld) |
| `range` | 1 | `read.range` |
| `request_key` | 11 | `{copy,delete,edit,grant,mkdir,mkedge,move,restore,revoke,rmedge,write}.request_key` |

Withheld parameters on `dev@4cfbc4a`: `authority` (22 ops) and `provenance` (`mkedge.provenance`). The retired `observations` parameter is already absent from `PARAMS` on `dev@4cfbc4a` (replaced by `paths: path_seq`).

### `ROW_FIELDS` and answer model shapes

- `ROW_FIELDS` (`src/vfs/results/projection.py:42`): 29 fields (`can_read`, `can_write`, `content`, `content_hash`, `count`, `created_at`, `data`, `deleted_at`, `depth`, `distance`, `executable`, `kind`, `lines`, `mime_type`, `path`, `range_length`, `range_start`, `regions`, `render_status`, `score`, `size_bytes`, `source`, `status`, `target`, `type`, `updated_at`, `version`, `vid`, `weight`).
- `RENDER_ONLY_FIELDS`: `rank` (excluded from `columns` enum).
- Critical finding from `EdgeChange`: `EdgeChange.source` is a `Path` string (e.g. `"/a.txt"`), whereas `EntryRow.source` is `Literal["text", "bytes"]`. Typing `WireRowPayload.source` as `Literal["text", "bytes"] | None` failed validation on `Rows[EdgeChange]` (`pydantic_core.ValidationError: rows.0.source Input should be 'text' or 'bytes'`). Typing `WireRowPayload.source: str | None = None` validates every `Rows[...]` subclass cleanly.

## 2. `probes/schema_and_wire_check.py`

- All 22 `input_schema(op)` schemas built with zero `$defs`/`$ref`, zero top-level `anyOf`/`oneOf`/`allOf`, `additionalProperties: false`, and zero leaked `authority`/`provenance`/`observations` properties.
- Per-op compact `input_schema` sizes range from `169 B` (`grants`) to `2,190 B` (`grep`); total across all 22 ops is `22,527 B`.
- `ResultPayload.model_json_schema()` compact size: `8,044 B` (with local `$defs`, `required: ['success', 'ops', 'errors']`, `additionalProperties: true`).
- `WireRowPayload` covers all 29 `ROW_FIELDS` (`missing=frozenset()`, `extra=set()`).
- `ResultPayload.model_validate(...)` succeeded on all 13 live `to_payload(include_bytes=False)` samples: `Rows[EntryRow]` (text and byte-stripped), `Rows[Change]`, `Rows[EdgeChange]`, `Rows[GrepHit]`, `Ranking` (including `score=NaN` serialized as `null`), `Graph`, `Grants` (grants + relabel, and members), `Maintenance`, `Run` (success and failed), and bare failed `Outcome`.
- `ResultPayload.model_validate(...)` rejected both a byte-bearing row (`data` present) and a row with `"data"` in `populated` with `ValidationError`.
- `mcp_types.methods.serialize_server_result("tools/list", rev, ...)` passed for all 5 revisions (`2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`, `2026-07-28`):
  - `2024-11-05`: `top_keys=['tools']`, `has_outputSchema=False`, `has_annotations=False`.
  - `2025-03-26`: `top_keys=['tools']`, `has_outputSchema=False`, `has_annotations=True`.
  - `2025-06-18`, `2025-11-25`: `top_keys=['tools']`, `has_outputSchema=True`, `has_annotations=True`.
  - `2026-07-28`: `top_keys=['cacheScope', 'resultType', 'tools', 'ttlMs']`, `has_outputSchema=True`, `has_annotations=True`.
  - Sample emitted annotations on `2026-07-28`:
    - `read`: `{'destructiveHint': False, 'openWorldHint': False, 'readOnlyHint': True}`
    - `mkdir`: `{'destructiveHint': False, 'openWorldHint': False, 'readOnlyHint': False}`
    - `write`: `{'destructiveHint': True, 'openWorldHint': False, 'readOnlyHint': False}`
    - `exec`: `{'destructiveHint': True, 'openWorldHint': True, 'readOnlyHint': False}`

## 3. `probes/call_args_prototype.py`

- All 31 invalid-payload cases returned a failed `Outcome` (`success=False`, `ErrorKind.invalid`, bounded message, zero dispatch):
  - Rejected `bool` and `float` for `int` (`limit`, `range` elements), out-of-bounds ints, wrong-length/negative `range`.
  - Rejected withheld `authority` and `provenance`, retired `observations`, extra top-level keys, missing required params, `null` for non-nullable params.
  - Rejected nested `Entry` with `owner_id`, both `content` and `data`, neither `content` nor `data`.
  - Rejected URL-safe base64 (`-_8=`), unpadded (`abc`), whitespace (`+/8=\n`), and non-ASCII (`éééé`).
  - Rejected non-finite (`inf`) and `bool` `Edge.weight`, reserved `edge_type='fs'`, root `Edge.source`.
  - Rejected duplicate `columns`, display-only `rank`, sentinel `default`, malformed `vid`, non-dict `arguments`.
  - Rejected bad `request_key` containing a space without echoing any character of the secret key.
  - Returned `Run(exit_code=2, success=False)` via `run_of(refused("exec", ...))` for invalid `exec` arguments.
- All 22 `AGENT_OPS` passed valid `call_args(op, arguments)` conversion and dispatched cleanly against a live in-memory SQLite `AsyncVirtualFileSystem` (including empty text `""`, empty base64 `"" -> b""`, standard base64 `"+/8=" -> b"\xfb\xff"`, per-entry `executable=True`, `read` with `range=[0, 1]` and `fetch_columns` widening for `columns=["data"]` returning `mime_type="application/octet-stream"`, `edit` with `EditOperation`, `chmod` batch `paths`, `mkedge`/`traverse`/`rmedge`, `copy`/`move` `TwoPathOperation` pairs, `delete`/`restore` with `if_vid`, `grant`/`grants`/`revoke`, `exec` returning `unsupported` exit 126, and `stat`/`ls`/`tree`/`glob`/`grep`/`search`).

## 4. `probes/edge_cases_and_scale.py`

- Confirmed `mcp_types.methods.serialize_server_result("tools/list", rev, ...)` does **not** strip `outputSchema` on `2024-11-05`/`2025-03-26` or `annotations` on `2024-11-05`; the schema builder must gate both by revision itself.
- Confirmed `Annotated[str, WithJsonSchema({"type": "string", "not": {"const": "data"}})]` emits `{"items": {"not": {"const": "data"}, "type": "string"}, "type": "array"}` for `populated` and `{"type": "null"}` for `data`, enforcing byte-free rows in both JSON Schema and Pydantic validation while remaining forward-compatible for new row fields.
- Measured 10,000-entry `write` batch through `call_args("write", {"entries": [...]})`: constructed 10,000 `Entry` instances in `410.1 ms` in a single linear pass.
