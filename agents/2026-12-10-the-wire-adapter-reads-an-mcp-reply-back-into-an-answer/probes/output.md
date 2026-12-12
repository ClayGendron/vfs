# Probe outputs — Wire adapter Landing 5 (`from_call_tool_result` + fail-closed `Run.from_payload`)

Executed on `dev` at commit `4cfbc4a` (branch `specs/policy-part-1-and-mcp-serving`, Python 3.13.18, `mcp-types==2.3.0`, `pydantic==2.12.5`) using `uv run python`.

## Probe 1: `probes/audit_from_payload.py`

Command: `timeout 20 uv run python agents/2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/probes/audit_from_payload.py`

### 1. `ANSWERS` inventory (`src/vfs/results/__init__.py:81-113`)

Total ops: 31 across 7 `Outcome` classes (10 concrete entries in `ANSWERS`):

- `Rows[EntryRow]`: `read`, `stat`, `ls`, `tree`, `glob`
- `Rows[GrepHit]`: `grep`
- `Ranking`: `search`
- `Graph`: `traverse`
- `Rows[Change]`: `write`, `edit`, `chmod`, `delete`, `restore`, `destroy`, `mkdir`, `move`, `copy`
- `Rows[EdgeChange]`: `mkedge`, `rmedge`
- `Grants`: `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`
- `Run`: `exec`, `cli`
- `Maintenance`: `rebuild`, `refresh`
- `Outcome`: `install_extensions`, `holds`

### 2. Live `Run.from_payload` bugs reproduced on `dev@4cfbc4a`

| Input payload | Observed `success` | Observed `exit_code` | Observed `stdout` | Observed error severity / kind | Finding |
|---|---|---|---|---|---|
| `{"ops": ["exec"], "exit_code": "boom", "stdout": "out"}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: corrupt status becomes exit `0` + success |
| `{"ops": ["cli"], "exit_code": 256, "stdout": "out"}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: out-of-range status becomes exit `0` + success |
| `{"ops": ["cli"], "exit_code": -1, "stdout": "out"}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: negative status becomes exit `0` + success |
| `{"ops": ["cli"], "exit_code": True, "stdout": "out"}` | `True` | `1` | `"out"` | none | Bug: JSON bool silently coerced to int (`False` -> `0`) |
| `{"ops": ["exec"], "stdout": 123, "exit_code": 1}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: bad `stdout` wipes valid `exit_code=1` to `0` |
| `{"ops": ["exec"], "stderr": ["x"], "exit_code": 1}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: bad `stderr` wipes valid `exit_code=1` to `0` |
| `{"ops": ["cli"], "statuses": "nope", "exit_code": 1}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: bad `statuses` wipes valid `exit_code=1` to `0` |
| `{"ops": ["cli"], "fuel_used": "many", "exit_code": 1}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: bad `fuel_used` wipes valid `exit_code=1` to `0` |
| `{"ops": 42, "exit_code": 1, "stdout": "out"}` | `True` | `0` | `""` | `warning` (`vfs.internal`) | Bug: bad `ops` wipes valid `exit_code=1` to `0` |
| `{"ops": ["exec"], "success": False, "exit_code": 0}` | `False` | `0` | `""` | `error` (`vfs.claim`) | Bug: failed `Run` reports `exit_code=0` |
| `{"ops": ["exec"], "success": True, "errors": [{"kind": "vfs.invalid", "message": "bad"}]}` | `False` | `0` | `""` | `error` (`vfs.invalid`) | Bug: failed `Run` reports `exit_code=0` (expected `2`) |
| `{"ops": ["exec"], "observations": []}` | `False` | `0` | `""` | `error` (`OLD_SHAPE`) | Bug: failed `Run` reports `exit_code=0` |
| `["not", "a", "dict"]` | `False` | `0` | `""` | `error` (`_hopeless`) | Bug: failed `Run` reports `exit_code=0` |
| `{"ops": ["exec"], "exit_code": 0, "errors": [{"bad": 1}]}` | `False` | `0` | `""` | `error` (quarantined error) | Bug: failed `Run` reports `exit_code=0` |

### 3. Audit of all other 6 `Outcome` subclasses on `dev@4cfbc4a`

- `Outcome`: bad `ops=123` -> `success=True, ops=()` + 1 envelope warning; unknown extra `future_field=42` preserved; missing `ops` -> `success=True, ops=()`; `success=False` with no errors -> `success=False` + fatal `vfs.claim`; old `observations` -> `success=False` + fatal `OLD_SHAPE`.
- `Rows[EntryRow]`: bad `next_after="/\x00bad"` + 1 valid row -> `success=True, rows=1, next_after=None, ops=()` + 1 envelope warning; 1 bad row + 1 valid row -> `success=True, rows=1, ops=('ls',)` + 1 row warning; bad `rows="not-a-list"` -> `success=True, rows=0` + 1 row warning.
- `Rows[Change]`, `Rows[EdgeChange]`, `Rows[GrepHit]`: each quarantines 1 bad row as `warning` while keeping valid siblings and `ops`.
- `Ranking`: bad `legs="not-a-dict"` or `lexical_stats=123` + 1 valid hit -> `success=True, rows=1, legs=None, lexical_stats=None, ops=()` + 1 envelope warning; `score=None` restores as `math.nan`; `score="not-a-float"` quarantines hit as warning.
- `Graph`: bad `ops=123` + 1 valid node -> `success=True, nodes=1, edges=0, ops=()` + 1 envelope warning; 1 bad node + 1 valid node -> `success=True, nodes=1` + 1 node warning; old shape `"rows"` key -> `success=False` + fatal `_OLD_WALK`.
- `Grants`: bad `relabel` + 1 valid grant -> `success=True, grants=(1,), relabel=None, ops=('set_posture',)` + 1 relabel warning; bad `ops=123` + 1 valid grant -> `success=True, grants=(1,), ops=()` + 1 envelope warning.
- `Maintenance`: bad `rendering` + 1 valid `embedding` -> `success=True, rendering=None, embedding=EmbeddingReport(...)` + 1 warning; bad `ops=123` + 1 valid `rendering` -> `success=True, rendering=RenderingReport(...)` + 1 envelope warning.

### 4. `EntryRow.data` base64 behavior & `mcp_types==2.3.0` inspection

- `EntryRow.model_validate` (`val_json_bytes="base64"`) accepts BOTH URL-safe `"-_8="` and standard `"+/8="` (both -> `b"\xfb\xff"`) and `""` (-> `b""`) with **no pre-decode size cap**.
- `mcp_types.CallToolResult` wire aliases: `content`, `structuredContent`, `isError`, `_meta`, `resultType`.
- `mcp_types.CallToolResult.model_validate({"content": [{"type": "video", "url": "https://x"}]})` **raises `ValidationError`** (`Input should be 'text'`), confirming why `from_call_tool_result` MUST accept raw JSON `Mapping` on ingress to preserve unknown future block types.

## Probe 2: `probes/prototype_inverse.py`

Command: `timeout 20 uv run python agents/2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/probes/prototype_inverse.py`

- **Base64 strictness & RFC 4648 §3.5**:
  - `base64.b64decode("AB==", validate=True)` silently returns `b"\x00"` (accepting non-zero pad bits).
  - Adding an O(1) canonical pad-bit check on the final 4-char quantum rejects `"AB=="` while accepting `""`, `"+/8="`, and `"AA=="`, and rejecting URL-safe `"-_8="`, unpadded `"SGVsbG8"`, whitespace `"SGVs\nbG8="`, non-ASCII `"éééé"`, embedded `"=AAA"`, and `"A==="`.
- **Fail-closed `Run.from_payload`**: all 11 damaged/failed cases (`exit_code="boom"`, `256`, `False`, `stdout=123`, `statuses="nope"`, `ops=42`, `success=False` no errors, fatal `vfs.invalid` with `exit_code=0`, non-mapping list, old `observations`, malformed error item) return `success=False` with `exit_code=126` (or `2` for `vfs.invalid`). Valid exit `0` and exit `1` preserve `success=True` and exact fields.
- **Native round-trips**: exact round-trip PASS across all 7 `Outcome` subclasses (`Rows[EntryRow]` + 3 images including 0-byte and duplicate paths + ignored `ResourceLink`, `Rows[Change]`, `Rows[EdgeChange]`, `Rows[GrepHit]`, `Ranking`, `Graph`, `Grants`, `Maintenance`, `Run`, `Outcome`).
- **Adversarial native tests**: wire row 0 quarantined shifts surviving rows to indices 0 and 1; block targeting `_meta={"dev.vfs/row": 0}` is rejected without touching surviving row 0; ambiguous duplicate path without `dev.vfs/row` is rejected; valid `_meta={"dev.vfs/row": 2}` attaches to surviving row 1 only; duplicate attachment, URL-safe base64, and MIME mismatch each emit 1 `vfs.internal` warning; unknown `{"type": "video", ...}` block preserved in `vfs.blocks["7"]`; contradictory `isError=True` with `structuredContent.success=True` synthesizes fatal `vfs.claim`; damaged native `Run` returns `success=False, exit_code=126`.
- **Foreign MCP tool replies**:
  - 7 mixed blocks (`text`, `image`, `audio`, embedded `resource` text & blob, `resource_link` with `javascript:` URI and `|`/`\n` in name, unknown `video\nfuture` block) + `structuredContent` -> `Rows[EntryRow]` at `at/0..6` with `structured`, `links` (`"3"`, `"4"`, `"5"`), and `vfs.blocks` (`"6"`), link rendered as `[link javascript:alert(1) text/html 99B -- evil?name 2]`, unknown as `[unknown block video future]`.
  - Empty `content` + non-dict `structuredContent=[1, 2, 3]` -> 1 `application/json` row at `at/0` with `"[1,2,3]"` + `structured` extra.
  - Foreign `isError=True` with 2 text blocks and 1 image + `structuredContent` -> `Run(success=True, exit_code=1, stdout="", stderr="line 1\nline 2", structured={"code": "RATE_LIMIT"})` — zero minted fatal `ErrorKind`, survives `run_of()` unchanged.
  - 10 MiB base64 bomb -> metadata-only row + `vfs.budget_exhausted.truncated` warning, zero raw base64 in error `data`.
  - Overlong synthetic path (1,023-byte `at` + `/0` = 1,025 bytes > `MAX_PATH_LENGTH`) -> quarantined warning, zero crash.

## Probe 3: `probes/edge_and_scale.py`

Command: `timeout 25 uv run python agents/2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/probes/edge_and_scale.py`

- **First-fit inbound media budgets (`[M+1, M, M, M, M-3, 4, 3]`, `M = 1 MiB`)**: admitted indices `[1, 2, 3, 4, 6]`, total raw bytes `4,194,304` (exact 4 MiB), spy count `base64.b64decode == 5` (zero decode allocations for oversized index 0 or overflowing index 5), 2 `vfs.budget_exhausted.truncated` warnings.
- **Legacy embedded `row["data"]` + media blocks**: matching `ImageContent` preserves body without double-charging; disagreeing `ImageContent` emits `vfs.internal` warning and preserves existing body (probe caught a subtle detail: exact raw length comparison before decode ensures disagreeing lengths report disagreement rather than a size-limit error); 2 MiB legacy `row["data"]` stripped BEFORE `EntryRow` decode with 0 decode calls and 1 `truncated` warning.
- **10,000-row native payload**: round-tripped cleanly in 343.1 ms (prototype validated rows twice; implementation uses single-pass `_from_payload_indexed`).
- **10,000 × 1 KB foreign blocks under `payload_bytes=32_768`**: stopped cleanly at 27 rows in `2.10 ms`, recording `vfs.elided == {"blocks": 9973}` (`27 + 9973 == 10000`).
- **Zero media budgets (`media_blocks=0`)**: rejects even 0-byte `""` image -> metadata-only row + `truncated` warning.
- **Empty foreign reply & forward-compatible unknown op `["versions"]`**: both handled cleanly.
