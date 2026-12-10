# Prior art: structured tool answers, bounded dual-channel replies, and byte-safe JSON serialization

Written on 2026-12-10 against `dev` at `4cfbc4a`. Covers three areas that govern landing 2 of the wire adapter: MCP `CallToolResult.structuredContent` conventions across revisions and harnesses, RPC and API patterns for keeping text and structured payloads in row-level lockstep under character and byte ceilings without corrupting schemas or cursors, and safe serialization of arbitrary `bytes` in open JSON fields.

## 1. MCP `CallToolResult.structuredContent` across revisions and harnesses

The Model Context Protocol introduced `CallToolResult.structuredContent` and `Tool.outputSchema` in revision `2025-06-18`, kept their shape in `2025-11-25` (adding JSON Schema 2020-12 as the default dialect and moving input-validation errors to `isError: true` via SEP-1303), and generalized `structuredContent` in `2026-07-28` (SEP-2106) from `{ [key: string]: unknown }` to any JSON value while making `resultType` required on every `Result` (SEP-2322). Revisions `2024-11-05` and `2025-03-26` have no `structuredContent` field and carry `content` blocks alone.

The specification carries a known tension (discussed upstream in `modelcontextprotocol/modelcontextprotocol` discussion #1563 and SEP-1624): `content` is described as the unstructured result while `structuredContent` is the typed result conforming to `outputSchema`, yet the specification's backwards-compatibility rule says a tool returning `structuredContent` SHOULD also return the serialized JSON inside a `TextContent` block.

Real harnesses diverge sharply in which channel reaches the model ([the 2026-10-15 block study](../../../context/research/studies/2026-10-15-agent-shell/08-mcp-content-blocks.md), Findings 8 and 9):

| Harness | What reaches the model when `structuredContent` is present | What reaches the model on `isError: true` | Transport / output caps |
|---|---|---|---|
| Claude Code | `content` blocks rendered; text > 50,000 chars persisted to file | text only, middle-truncated past ~11,000 chars | 25,000 tokens default; 16 MiB HTTP/SSE/WS frame cap |
| `claude-agent-sdk-python` | `content` blocks passed; `structuredContent` passed through | passed | inherits CLI caps |
| OpenCode | `structuredContent` becomes the primary model-facing `output` | joined `text` blocks only (`structuredContent` discarded) | provider context |
| Codex | `structuredContent` JSON **replaces the entire `content` array** (`codex-rs/protocol/src/models.rs:2448-2465`) | `success: false` on output | truncates large structured content in history |
| Gemini CLI | `content` blocks rendered | — | provider context |

The operational consequence for vfs is decisive: `content[0].text` and `structuredContent` are consumed independently by different harnesses. A harness like Codex discards `content` whenever `structuredContent` is non-null, so an unbounded `structuredContent` bypasses the text character budget completely, and any fact shown only in `content` is invisible to Codex. Conversely, Claude Code and legacy clients read `content[0].text`, so any row or cursor shown only in `structuredContent` is invisible to them. Both channels must therefore represent the exact same kept items, the exact same continuation cursor, and the exact same rolled error set, independently and within their respective budgets.

The official Python SDK (`mcp` 2.3.0 / `mcp-types` 2.3.0) validates server results per revision through `mcp_types.methods.serialize_server_result("tools/call", revision, wire)` (`src/mcp-types`). As verified in landing 1, `serialize_server_result` stamps or validates revision-specific shapes (`resultType` on `2026-07-28`), rejects non-object `structuredContent` on `2025-06-18` and `2025-11-25`, and validates earlier revisions against the `2025-11-25` wire model; omitting `structuredContent` on `2024-11-05` and `2025-03-26` is therefore enforced by the adapter itself. Keeping vfs's `structuredContent` always a JSON object ensures uniform validity across all three structured revisions (`2025-06-18`, `2025-11-25`, `2026-07-28`).

## 2. Keeping text and structured payloads in lockstep under budgets and cursors

### Dual-channel lockstep and whole-item boundaries

Production APIs and protocols separate truncation signalling from data items rather than slicing serialized strings:

- **LSP `CompletionList` (`isIncomplete: boolean`)**: when an item cap stops a list early, every returned item is complete and schema-valid, and a separate boolean signals incompleteness so the client knows to refine or re-query rather than trusting the list as exhaustive.
- **GitHub REST API Git Trees (`truncated: true`)**: returns whole tree entries up to the limit (100,000 entries or 7 MB response limit) and sets `truncated: true` alongside the complete entries; partial entries are never emitted.
- **Stripe List API (`data`, `has_more`, `starting_after`)**: keyset pagination returns complete objects in order, signals continuation with `has_more`, and uses the last returned object's ID as `starting_after` so no item is skipped or duplicated when a page stops early.
- **MCP Storekit / dual-response reporting patterns**: pair a human-readable summary in `TextContent` with a schema-conforming structured payload carrying explicit pagination cursors (`nextPage` / `hasMore`) and item caps, never truncating mid-JSON or emitting mismatched row sets between summary and structured data.

For vfs, partial-line text slicing works for `Run` because `stdout` and `stderr` are plain text streams whose head is itself a valid stream prefix. For structured verb answers (`Rows`, `Ranking`, `Graph`, `Grants`), slicing a single multiline `EntryRow.content` or `GrepHit` half-way creates an unrepresentable state: putting the truncated string into `EntryRow.content` would disagree with the row's `content_hash`, `size_bytes`, and `populated` mask, whereas omitting the row from `structuredContent["rows"]` while leaving half of it in `content[0].text` breaks 1:1 correspondence between channels. Taking only whole item blocks on the wire (omitting a partially-fitting multiline item from both channels and naming it in the truncation marker and `vfs.elided`) preserves both schema integrity and exact channel parity.

### Bounding structured JSON size without breaking schemas or cursors

gRPC sets a 4 MiB default message size ceiling (`grpc.max_receive_message_length = 4 * 1024 * 1024` bytes) to protect servers and clients from single-call memory spikes, returning `RESOURCE_EXHAUSTED` when exceeded. HTTP/SSE/WebSocket MCP transports enforce frame limits around 10–16 MiB (Claude Code documents a 16 MiB frame limit; XLabs notes 10 MiB practical limits in MCP proxies).

A character ceiling on rendered text does **not** bound structured JSON size for two reasons measured directly on vfs at `4cfbc4a` (`probes/wire_fit_prototype.py`):

1. **Unprojected fields ride in the structured row**: an `ls` with default path-only projection renders 4 rows in 43 text characters, yet if each `EntryRow` holds 1.5 MiB of `content`, the byte-free structured payload is 6,000,534 bytes (> 4 MiB).
2. **JSON escaping expands control characters up to 6×**: 500,000 `\x01` characters expand to 3,000,084 UTF-8 bytes in compact JSON (`\u0001`).

Incremental accounting against a 4 MiB (`4 << 20` bytes) compact UTF-8 JSON ceiling (`json.dumps(..., ensure_ascii=False, separators=(",", ":")).encode("utf-8")`) solves both:

- Reserve the mandatory envelope (`success`, `ops`, bounded `errors`, `next_after` at worst-case path width, and the `vfs.elided` warning) up front so the schema is never broken and the truncation record always fits.
- Admit each candidate item block only when **both** its rendered text fits the remaining character allowance **and** its byte-free compact JSON fits the remaining structured-byte allowance.
- Stop at the first item that fails either bound; compute the listing continuation cursor (`resume_key` from `src/vfs/results/paging.py:120`) from the **finally kept** items only, so neither channel ever emits a cursor that skips an item dropped by the byte ceiling.
- Bound optional open extras in deterministic sorted-key order after mandatory fields, counting dropped extras in `vfs.elided["extras"]`, so no hostile extra can blow past the 4 MiB frame or crowd out the answer's verdict.

Separately, `Outcome._rolled_errors()` (`src/vfs/results/envelope.py:442-466`) has two unbounded dimensions on adversarial or cross-mount payloads:

1. **Distinct keys**: grouping by `(kind, severity, retryable)` keeps one head per distinct key; 10,000 distinct peer kinds (`x.peer.err_00000`..`x.peer.err_09999`) produce 10,000 entries (1,242,266 bytes of JSON and 452,222 characters of text).
2. **Source lists**: each rollup entry builds `sources = [str(e.source) for e in tail if e.source is not None]`; 10,000 same-kind warnings from distinct mounts produce a 9,999-element list (150,356 bytes) inside one rollup entry.

Capping retained keys at `max_errors` (default 100) in fatal → warning → info order, dropping the unbounded `sources` list from wire rollups, and folding all excess groups into at most three severity-preserving summary entries (`error`, `warning`, `info`) bounds both structured error count (`<= 2 * max_errors + 3`) and JSON size while conserving every input error count and preserving `isError == (not success)`.

## 3. Safe serialization of arbitrary `bytes` in open JSON fields

RFC 8259 §8.1 mandates UTF-8 for JSON text and provides no native binary type (unlike CBOR, RFC 8949, which defines Major Type 2 byte strings and converts to base64url when projecting to JSON per RFC 8949 §6.1). Python JSON serializers handle raw `bytes` inconsistently:

- **`json.dumps` (stdlib)**: raises `TypeError: Object of type bytes is not JSON serializable`.
- **`orjson`**: raises `orjson.JSONEncodeError` (subclass of `TypeError`) unless a `default` hook encodes them.
- **Pydantic v2 (`BaseModel.model_dump_json`)**: respects `ser_json_bytes="base64"` (which encodes as **URL-safe base64**, e.g. `b"\xfb\xff"` → `"-_8="`) on models that declare it (`EntryRow` at `src/vfs/models/entry.py:530`), **not** on models that omit it (`Outcome`, `ResultError`, `Ranking`). On models without `ser_json_bytes`, `pydantic-core` attempts UTF-8 decoding of `bytes` and `bytearray` inside `dict[str, Any]` or `extra="allow"` fields: valid UTF-8 (`b"abc"`) silently turns into `"abc"`, invalid UTF-8 (`b"\xff\xfe"`) raises `PydanticSerializationError: invalid utf-8 sequence`, and `memoryview` always raises `PydanticSerializationError: Unable to serialize unknown type` (verified in `probes/bytes_walk.py`; same failure class reported upstream in `pydantic/pydantic-ai#1492`).

Standard practice for JSON wire boundaries carrying open metadata (error `data`, open extras) is a single pre-serialization walk over container types (`dict`, `list`, `tuple`) that handles all three Python buffer types (`bytes`, `bytearray`, `memoryview`) deterministically independent of byte content:

- **Byte-free default (`include_bytes=False`)**: replace any `bytes`/`bytearray`/`memoryview` with a fixed-shape, length-preserving text placeholder `"[bytes <n>B]"` (aligning with `render_placeholder`'s exact byte-count grammar and avoiding `null` substitution or silent key deletion). Cost is zero byte copies and O(nodes in error data + extras), measured at 0.50 ms per 100 errors (`probes/bytes_walk.py`).
- **Opt-in byte-carrying mode (`include_bytes=True`)**: encode with `base64.urlsafe_b64encode(raw).decode("ascii")`, matching `EntryRow.model_config`'s `ser_json_bytes="base64"` so every byte value in `to_payload(include_bytes=True)` uses one encoding.
- **Raw media-bearing protocol blocks on the MCP wire**: foreign tool blocks preserved under open extra `"vfs.blocks"` (from landing 5) store base64 media as JSON strings (`data` on `image`/`audio`, `resource.blob` on `resource`), not Python `bytes`. Because ordinary caller strings are opaque, the adapter strips only those specific media-carrier keys inside `"vfs.blocks"` when re-projecting to MCP, preserving the enclosing block's metadata (`type`, `mimeType`, `uri`) without decoding untrusted base64.
