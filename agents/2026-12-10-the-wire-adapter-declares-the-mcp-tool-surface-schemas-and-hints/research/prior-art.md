# Prior art: MCP tool surface, JSON Schema 2020-12 client compatibility, and strict Python wire coercion

Collected on 2026-12-10 against MCP revisions `2024-11-05` through `2026-07-28`, `mcp-types 2.3.0`, live `dev@4cfbc4a`, and current MCP client behavior across Claude, OpenAI/Codex, Gemini, and VS Code Copilot.

## 1. MCP `Tool`, `inputSchema`, `outputSchema`, and `ToolAnnotations` across revisions

Every MCP `tools/list` response carries a list of `Tool` descriptors (`mcp_types.Tool`). The protocol evolved tool metadata across five released revisions (`mcp_types.version.KNOWN_PROTOCOL_VERSIONS`):

| Revision | `inputSchema` | `annotations` (`ToolAnnotations`) | `outputSchema` | `tools/list` envelope |
|---|---|---|---|---|
| `2024-11-05` | Required, root `type: "object"` | Absent (not defined) | Absent (not defined) | `tools`, optional `nextCursor` |
| `2025-03-26` | Required, root `type: "object"` | Added (`title`, `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) | Absent (not defined) | `tools`, optional `nextCursor` |
| `2025-06-18` | Required, root `type: "object"` | Present | Added, root `type: "object"` required | `tools`, optional `nextCursor` |
| `2025-11-25` | Required, root `type: "object"`, JSON Schema 2020-12 default dialect (SEP-1613); input errors are tool execution errors (`isError: true`, SEP-1303) | Present | Present, root `type: "object"` required | `tools`, optional `nextCursor` |
| `2026-07-28` | Required, root `type: "object"`, any JSON Schema 2020-12 keyword; external `$ref` auto-fetch forbidden (SEP-2106) | Present | Present, any JSON Schema 2020-12 value (SEP-2106) | Required `resultType`, `ttlMs`, `cacheScope` (SEP-2322, SEP-2549) |

Key normative contracts from MCP `2025-11-25` and `2026-07-28` (`context/research/studies/2026-10-15-agent-shell/08-mcp-content-blocks.md`, `mcp_types` 2.3.0):

- **Output contract**: When a tool declares `outputSchema`, the server MUST return `structuredContent` conforming to it on every call (success and failure alike when `structuredContent` is emitted). Keeping `outputSchema` rooted at `type: "object"` satisfies `2025-06-18`, `2025-11-25`, and `2026-07-28` uniformly; omitting `outputSchema` on `2024-11-05` and `2025-03-26` matches the adapter's `TEXT_ONLY_REVISIONS` rule (`src/vfs/mcp/adapter.py:54`).
- **Revision-gating gap in `mcp-types 2.3.0`**: `mcp_types.methods.serialize_server_result("tools/list", rev, data)` validates all pre-2026 revisions against the `2025-11-25` wire model (`probes/edge_cases_and_scale.py`). It does not strip `outputSchema` on `2024-11-05`/`2025-03-26` or `annotations` on `2024-11-05`. The schema projector itself must omit `outputSchema` on `TEXT_ONLY_REVISIONS` and omit `annotations` on `2024-11-05`.
- **SEP-1303 (2025-11-25)**: Input validation failures on a known tool (bad argument types, out-of-range numbers, unknown argument keys, bad base64) are reported as tool execution errors (`CallToolResult` with `isError: true`) so the model receives actionable feedback to self-correct, while unknown tool names and malformed JSON-RPC envelopes remain protocol errors (`-32602`).

## 2. `ToolAnnotations` semantics and client approval behavior

`ToolAnnotations` defines four boolean hints whose omitted defaults are intentionally pessimistic (`mcp_types.ToolAnnotations`; MCP blog, March 2026):

| Hint | Default if omitted | Meaning | How major clients act on it |
|---|---|---|---|
| `readOnlyHint` | `false` | Tool does not modify its environment | Claude, OpenAI `require_approval`, Codex (`auto`), and LangChain Deep Agents Code use `readOnlyHint: true` to classify tools as read-only / eligible for auto-approval or one-click bulk approval. |
| `destructiveHint` | `true` | Meaningful when `readOnlyHint == false`: `true` if tool may destroy/overwrite state, `false` if purely additive | Claude's Tool Permissions UI requires `readOnlyHint: true` **with** `destructiveHint: false` to group a tool as Read-only; LangChain Deep Agents Code requires `destructiveHint` absent/null/`false` beside `readOnlyHint: true`. Codex prompts in `auto` mode whenever `destructiveHint` is `true` or absent. |
| `idempotentHint` | `false` | Meaningful when `readOnlyHint == false`: calling again with the same arguments has no additional effect | Safe to omit when uncertain; omitting reads as `false`. Must never be `true` if any call form applies twice (e.g., `write(append=True)` or `edit` where new text contains old). |
| `openWorldHint` | `true` | `true` if tool reaches external entities; `false` if domain is closed | Codex's `auto` mode treats an absent `openWorldHint` as `true` (requiring approval on non-read-only tools). Setting `openWorldHint: false` on closed VFS namespace verbs and `openWorldHint: true` on `exec` (which runs arbitrary host tools / connected MCP servers) follows MCP's March 2026 guidance and matches Composio's execute meta-tool (`destructiveHint: true, openWorldHint: true`). |

Consequence for `exec`: an execution verb that invokes arbitrary scripts, host tools, or external MCP tools must never receive `destructiveHint: false` or `openWorldHint: false`; it requires `readOnlyHint: false`, `destructiveHint: true`, `openWorldHint: true`, and omitted `idempotentHint`.

## 3. JSON Schema Draft 2020-12 compatibility across MCP clients

MCP `2025-11-25` and `2026-07-28` make JSON Schema 2020-12 the default dialect, but real MCP clients translate `inputSchema` into provider function-calling grammars with strict subsets:

- **Anthropic / Claude**: Rejects `$ref` anywhere in a custom tool's `input_schema` and rejects top-level `oneOf`, `anyOf`, and `allOf` (observed in production in OmniRoute #13552, September 2026). Accepts `additionalProperties: false`, `type` arrays (`["string", "null"]`), `enum`, and basic regex `pattern` (no backreferences, lookahead, or word boundaries).
- **OpenAI / Codex**: Strict mode requires `additionalProperties: false` on object definitions and rejects empty `{}` schemas for `additionalProperties`. Accepts `type: ["T", "null"]` for nullable fields, `enum`, `minimum`/`maximum`, `minItems`/`maxItems`.
- **Gemini**: Supports `type` arrays (`["string", "null"]`), `properties`, `required`, `additionalProperties` (boolean or schema), `enum`, `minimum`/`maximum`, `items`, `minItems`/`maxItems`. Legacy/bridge adapters (LangChain Google GenAI, older Gemini endpoints) frequently reject `anyOf` and `oneOf` in tool input schemas.
- **VS Code Copilot / Azure Foundry**: Client-side tool validators have rejected `anyOf`/`oneOf`/`allOf` combinators (VS Code #277462) and Draft 2020-12-only keywords like `prefixItems` when compiled by older Draft-07 AJV instances (VS Code #318984, Firecrawl #118), and break when `properties` is absent on an object schema (Copilot CLI #1825).
- **External `$ref` prohibition**: MCP 2026-07-28 (SEP-2106) prohibits dereferencing external `$ref` URLs for SSRF protection.

Portable `inputSchema` subset that works across all four clients and both Draft-07 and Draft 2020-12 validators:

1. Root is always `{"type": "object", "properties": {...}, "additionalProperties": false}` (with `"required": [...]` when non-empty).
2. Inline all nested item schemas (`Entry`, `Edge`, `EditOperation`, `TwoPathOperation`) — zero `$defs` and zero `$ref` in `inputSchema`.
3. Zero `oneOf`, `anyOf`, or `allOf` combinators anywhere in `inputSchema`: use `"type": ["<T>", "null"]` (adding `null` to `"enum"` when `enum` is present) for nullable optional parameters, and express `write.entries` items as a single closed object with nullable `content`, `data`, and `executable` while enforcing mutual exclusivity in `call_args`.
4. Represent fixed-length homogeneous tuples (`read.range`) with `"type": ["array", "null"], "items": {"type": "integer", "minimum": 0, "maximum": 2147483647}, "minItems": 2, "maxItems": 2` instead of Draft 2020-12-only `prefixItems`.
5. Keep `additionalProperties: false` on every closed object (`inputSchema` root and all four nested item objects), and use typed `additionalProperties: {"type": ...}` only for genuine map parameters (`if_vids`, `env`) and open `{"type": "object"}` only for `exec.arguments`.
6. For `outputSchema`: MCP `outputSchema` is validated by JSON Schema 2020-12 validators on the server/client boundary rather than compiled into an LLM tool-calling grammar ("unrelated to LLM structured outputs", MCP `2026-07-28` `tools.mdx:496-500`), so Pydantic's `ResultPayload.model_json_schema()` with local `$defs` avoids duplicating the 29-field row schema across `rows` and `nodes` (~8.0 KB compact) while remaining rooted at `type: "object"` for `2025-06-18` compatibility.

## 4. Strict Python wire-argument coercion and validation

Python's type system and Pydantic's default (lax) validation carry well-known traps at a JSON wire boundary:

- **`bool` is a subclass of `int` in Python**: `isinstance(True, int)` is `True`, so naive checks silently coerce JSON `true`/`false` to `1`/`0` for `limit`, `max_depth`, `range`, or `weight`. Strict wire decoders must check `type(value) is int` (or `isinstance(value, int) and not isinstance(value, bool)`) and reject `float` for integers (`1.0` is a JSON number, not an integer in Python after `json.loads`).
- **Non-finite floats**: Python's `json.loads` accepts `NaN`, `Infinity`, and `-Infinity` by default unless forbidden, and programmatic callers in tests can pass `float("inf")` directly. Numeric fields (`Edge.weight`, `Edge.distance`) must check `not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)`.
- **Pydantic `strict=True` Python vs JSON divergence**: Calling `model_validate(decoded_dict, strict=True)` rejects lists for tuple fields and strings for `datetime`/`Path` in ways that differ from `model_validate_json(..., strict=True)`. Explicit per-`ParamKind` projection in `call_args(op, arguments)` driven directly from `vfs.params.PARAMS[op]` avoids both silent lax coercion and Pydantic's Python/JSON strictness mismatch, enforces `WITHHELD` rejection before dispatch, and guarantees one source of truth between `input_schema(op)` and `call_args(op, arguments)`.
- **Strict standard base64**: Python's `base64.b64decode(s)` without `validate=True` silently ignores non-alphabet characters (whitespace, URL-safe `-`/`_`, punctuation). Even with `validate=True`, enforcing `s.isascii()`, exact alphabet `A-Za-z0-9+/=`, and `len(s) % 4 == 0` guarantees RFC 4648 §4 standard padded base64 and refuses URL-safe base64 (`-_8=`), whitespace, and unpadded inputs without ever echoing caller bytes in error messages.
- **No secret echoing**: `request_key` refusals must delegate to `request_key_violation()` (`src/vfs/storage/request_keys.py:29-42`), which never repeats any character of the key; similarly, `call_args` must bound refusal messages and never echo raw `content`, `data`, `stdin`, or `request_key` values.
