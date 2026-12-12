# Prior art: MCP content blocks across revisions, base64 encoding, and RFC 3986 / RFC 8089 URI codecs

Compiled on 2026-12-10 from the MCP specification history (`2024-11-05` through `2026-07-28`), the repo's 2026-10-15 block study (`context/research/studies/2026-10-15-agent-shell/08-mcp-content-blocks.md`), installed `mcp-types==2.3.0` probes (`probes/output.md`), RFC 4648, RFC 3986, and RFC 8089.

## 1. MCP content block vocabulary across all five revisions

| Protocol revision | `CallToolResult.content` block types defined | `structuredContent` | `_meta` on content blocks | `Annotations` fields | `Result.resultType` |
|---|---|---|---|---|---|
| `2024-11-05` | `text`, `image`, `resource` | No | No | None | No |
| `2025-03-26` | `text`, `image`, `audio`, `resource` | No | No (added broadly in `2025-06-18`, PR #710) | `audience`, `priority` | No |
| `2025-06-18` | `text`, `image`, `audio`, `resource_link`, `resource` | Yes (JSON object) | Yes (`Record<string, unknown>`) | `audience`, `priority`, `lastModified` | No |
| `2025-11-25` | `text`, `image`, `audio`, `resource_link`, `resource` (gains `icons?`) | Yes (JSON object) | Yes (`MetaObject` reverse-DNS grammar; 2nd label `mcp`/`modelcontextprotocol` reserved) | `audience`, `priority`, `lastModified` | No |
| `2026-07-28` | `text`, `image`, `audio`, `resource_link`, `resource` | Yes (any JSON value) | Yes (`MetaObject`) | `audience`, `priority`, `lastModified` | Required (`"complete"` / `"input_required"`) |

Key protocol facts affecting Landing 3:

1. **No video, PDF, or arbitrary binary content block exists in any MCP revision.** `ContentBlock` in `2026-07-28` is still the closed five-type union (`TextContent | ImageContent | AudioContent | ResourceLink | EmbeddedResource`). `mcp_types.methods.serialize_server_result` rejects `"type": "video"` with `ValidationError`.
2. **`mcp-types==2.3.0` does not enforce legacy content-block restrictions.** Its wire validator maps all pre-2026 revisions (`2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`) onto the `2025-11-25` Pydantic model (`probes/mcp_types_blocks.py`). Consequently, `serialize_server_result("tools/call", "2024-11-05", ...)` silently accepts `AudioContent`, `ResourceLink`, `_meta`, and `structuredContent`. The adapter itself must enforce the legacy downgrade on `2024-11-05` and `2025-03-26`.
3. **Why `2025-03-26` is grouped with `2024-11-05` for audio suppression.** Although MCP `2025-03-26` introduced `AudioContent`, it lacked `ResourceLink`, `structuredContent`, `Annotations.lastModified`, and content-block `_meta` (PR #710 landed in `2025-06-18`). Grouping both pre-`2025-06-18` revisions into `TEXT_ONLY_REVISIONS` matches Source Decision 8 and Landing 1 Decisions 7 and 14, guarantees every emitted `AudioContent` carries its `dev.vfs/path` `_meta` key, and leaves `ImageContent` on legacy revisions without `_meta` so strict `2024-11-05` and `2025-03-26` decoders accept it.
4. **Reverse-DNS `_meta` grammar (`2025-11-25`+).** Prefix labels are dot-separated, start with a letter, end with an alphanumeric, and terminate in `/`. Second labels `mcp` and `modelcontextprotocol` are reserved. The keys `dev.vfs/path`, `dev.vfs/version`, and `dev.vfs/row` conform to the grammar and do not collide with reserved prefixes.
5. **Resource links and `resources/read`.** `ResourceLink` requires `uri` and `name`, and optionally carries `description`, `mimeType`, `size` (raw bytes before base64), `annotations` (`lastModified` ISO-8601), and `_meta`. The spec explicitly permits tool-returned `ResourceLink` URIs not to appear in `resources/list`.

## 2. Base64 encoding expectations (RFC 4648 §4 vs URL-safe)

- **MCP schemas annotate `ImageContent.data`, `AudioContent.data`, and `BlobResourceContents.blob` with `@format byte`**, which in JSON Schema / OpenAPI / RFC 4648 §4 means **standard base64** (alphabet `A-Z`, `a-z`, `0-9`, `+`, `/`, padded with `=` to a multiple of 4 characters, no embedded newlines).
- Python's `base64.b64encode(raw).decode("ascii")` produces exact RFC 4648 §4 standard padded base64: `b"\xfb\xff"` encodes to `"+/8="`, and empty bytes `b""` encode to `""` (valid RFC 4648 §4 empty encoding, verified accepted by `mcp_types` and the MCP Conformance Toolkit).
- **Contrast with `EntryRow`'s internal Pydantic serialization**: `EntryRow.model_config` (`src/vfs/models/entry.py:530`) sets `ser_json_bytes="base64"`, which Pydantic v2 encodes with **URL-safe** base64 (`b"\xfb\xff"` → `"-_8="`). Standard MCP clients (`data:<mime>;base64,...` data URLs in Codex, OpenAI/Anthropic/Gemini vision APIs, browsers) expect standard `+`/`/` base64 and reject `-`/`_`. The adapter must therefore always encode `ImageContent.data` and `AudioContent.data` with `base64.b64encode`, never reusing `EntryRow`'s URL-safe serializer, while keeping `structuredContent` completely byte-free.

## 3. MCP client and harness handling of media blocks and links

From `context/research/studies/2026-10-15-agent-shell/08-mcp-content-blocks.md` Findings 8 and 9:

| Block type | Claude Code | OpenCode | Codex | Gemini CLI (July memo) |
|---|---|---|---|---|
| `text` | Rendered (always) | Passed (or `structuredContent` primary) | Passed (replaced by `structuredContent` when present) | Passed |
| `image` (PNG/JPEG/GIF/WebP) | Inline, scaled; original saved to `tool-results` | Pulled to following user message as file part | `input_image` data URL; text placeholder if no vision | Inline data (Gemini-3) |
| `audio` | Unverified; dropped w/ warning in `claude-agent-sdk-python` | File item inside tool result (provider-dependent) | `input_audio`; text placeholder if unsupported | Stripped with system note |
| `resource_link` | Dropped in 2.1.117 (#53453); flattened in SDK | Flattened to bare `uri` only | Flattened to raw JSON text | Prose `[Link to <title>: <uri>]` |
| `resource` (blob) | Ignored in 2.1.117; dropped in SDK | Media if `mimeType` set | Raw JSON text (base64 dumped into context!) | Stripped |
| Unsupported MIME (`video/*`, `application/pdf`, `image/tiff`, `application/octet-stream`) | Not accepted as `ImageContent` | Only `image/*` and `application/pdf` promoted | Unknown/blob dumped as raw JSON | Stripped |
| Auto-fetches `resource_link`? | No | No | No | No |

Design consequences for Landing 3:

1. **Closed inline image accept-list (`image/png`, `image/jpeg`, `image/gif`, `image/webp`).** Matches Claude Code's documented inline set and major vision providers. Unsupported image formats (`image/tiff`, `image/bmp`, `image/avif`, `image/heic`) never travel as `ImageContent` and degrade to `ResourceLink`.
2. **Never emit `EmbeddedResource` blobs.** Codex dumps embedded blob base64 directly into the model's text context, and Claude Code ignores them. Non-inline binaries use `ResourceLink` only.
3. **Never emit `image/svg+xml` or `text/*` stored as bytes as `ImageContent` or `ResourceLink`.** Vision providers reject SVG as raster images, and text-typed binaries already render their placeholder plus any fetched text rendering in `TextContent`.
4. **Never rely on block ordering or `annotations` for load-bearing facts.** Because OpenCode and Gemini CLI pull media out of interleaving and Codex/OpenCode may display `structuredContent` instead of `content`, `TextContent` always comes first, `structuredContent` stays self-sufficient and byte-free, and every following media/link block carries `_meta["dev.vfs/path"]` (plus optional `dev.vfs/version` and disambiguating `dev.vfs/row`). Only `annotations.lastModified` is set on `ResourceLink` when `updated_at` is populated.
5. **16 MiB transport ceiling.** Claude Code enforces a 16 MiB cap on HTTP/SSE responses and WebSocket messages. Bounding `TextContent` (32,768 chars), `structuredContent` (4 MiB), inline media raw bytes (4 MiB across ≤8 blocks, ≤1 MiB each → ≤5.33 MiB base64), and media/link metadata JSON (4 MiB independent allowance) bounds the worst-case reply at 13.52 MiB, preserving headroom under 16 MiB.

## 4. RFC 3986 and RFC 8089 URI conventions and edge cases

1. **Custom scheme with empty authority (`vfs:///...`).** Per RFC 3986 §3.2 and RFC 8089 §2 (the `file:///` local-file convention), an empty authority followed by an absolute path is written `scheme:///path` (three slashes for root `vfs:///` and three slashes before the first segment `vfs:///notes/a.md`). MCP `2026-07-28` (`server/resources.mdx:366-400`) explicitly authorizes RFC 3986 custom schemes and warns against `file://` when a client might mistake it for local host disk access.
2. **RFC 3986 percent-encoding on produce (`vfs_uri`).** RFC 3986 §2.3 defines `unreserved = ALPHA / DIGIT / "-" / "." / "_" / "~"`. All other octets (UTF-8 encoded) — including space (`%20`), `#` (`%23`), `?` (`%3F`), `%` (`%25`), non-ASCII UTF-8 bytes, brackets, pipes, backslashes, and `sub-delims` — are percent-encoded with **uppercase** hexadecimal digits per RFC 3986 §2.1 and §6.2.2.1. Forward slashes `/` are preserved as path delimiters (`urllib.parse.quote(path, safe="/", encoding="utf-8", errors="strict")`).
3. **Strict RFC 3986 validation on consume (`path_from_vfs_uri`).**
   - **Scheme and authority**: require exact `vfs:///` prefix (empty authority, absolute path). Reject `vfs:/a` (no authority delimiter), `vfs://` (empty path), `vfs://host/a` or `vfs://user@host/a` (non-empty authority), `file:///...`, `http:///...`, and non-lowercase `VFS:///...` (matching MCP's literal `vfs:///{+path}` RFC 6570 template).
   - **Query and fragment delimiters**: reject literal `?` and `#` before percent-decoding. Encoded `%3F` and `%23` remain valid filename characters inside segments.
   - **Allowed raw path characters (`pchar / "/"`)**: RFC 3986 §3.3 allows only `unreserved`, `sub-delims` (`!$&'()*+,;=`), `:`, `@`, `/`, and valid `%XX` escapes. Raw spaces, raw control characters, raw non-ASCII, and forbidden ASCII (`[ ] < > " { } | \ ^ \``) are rejected. Both uppercase and lowercase hex digits in `%XX` are accepted on decode per RFC 3986 §2.1.
   - **Malformed percent-escapes**: Python's `urllib.parse.unquote` silently passes `%ZZ`, `%2`, and trailing `%` through unchanged (`probes/uri_codec_prototype.py`). The decoder must validate every `%` against `%[0-9A-Fa-f]{2}` before unquoting.
   - **Percent-encoded slash (`%2f` / `%2F`)**: under RFC 3986 §2.2, `/` is a delimiter whereas `%2F` is a literal slash inside one segment. Decoding `%2F` before splitting segments causes path-traversal / segment-splitting confusion, and VFS path segments forbid `/` (`src/vfs/paths.py:621`). Reject `%2f` and `%2F` outright.
   - **Dot-segments, empty segments, and segment whitespace**: VFS's `normalize_path` (`src/vfs/paths.py:530-553`) silently resolves `.` and `..`, collapses `//`, drops trailing `/`, and strips leading/trailing segment whitespace. For a resource URI decoder facing untrusted `resources/read` inputs, silently normalizing `vfs:///a/../b`, `vfs:///%2e%2e/b`, `vfs:////a`, `vfs:///a/`, or `vfs:///%20a` introduces traversal and cache-key aliasing hazards. The codec rejects empty segments (except root `vfs:///`), dot-segments `.` and `..` (raw or percent-encoded), and leading/trailing segment whitespace.
   - **Single decode and strict UTF-8**: decode each segment once (`errors="strict"`), rejecting invalid UTF-8 (`%FF`, overlong `%C0%AF`, UTF-8 surrogates `%ED%A0%80`) and preserving `%2520` as literal `%20`.
   - **Kernel `Path` gate and DoS bound**: apply an early character length guard (`len("vfs://") + 3 * MAX_PATH_LENGTH = 3,078` chars, which admits every valid 1,024-byte UTF-8 path even when 100% percent-encoded) and pass the decoded path through `validate_path` + `Path` (`src/vfs/paths.py:572`, `:179`) to reject NUL (`%00`), C0/DEL/C1 control characters, lone surrogates, bidi/format characters (`U+202E`, `U+200B`, `U+FEFF`), >255-byte segments, and >1,024-byte paths, while NFC-folding Unicode and preserving ASCII/Unicode case sensitivity.
