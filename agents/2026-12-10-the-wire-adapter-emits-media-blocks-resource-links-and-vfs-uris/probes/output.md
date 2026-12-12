# Probe outputs (checked against `dev` at `4cfbc4a`)

All probes ran with `uv run python` inside `.venv` on `dev@4cfbc4a` (`mcp-types==2.3.0`).

## 1. `probes/mcp_types_blocks.py`

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/probes/mcp_types_blocks.py`

Key findings:

- Installed `mcp-types` version is `2.3.0`; `KNOWN_PROTOCOL_VERSIONS` is `['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25', '2026-07-28']`.
- `ImageContent` fields: `type='image'`, `data: str` (required), `mime_type: str` (alias `mimeType`, required), `annotations: Annotations | None`, `meta: dict[str, Any] | None` (alias `_meta`).
- `AudioContent` fields: `type='audio'`, `data: str` (required), `mime_type: str` (alias `mimeType`, required), `annotations: Annotations | None`, `meta: dict[str, Any] | None` (alias `_meta`).
- `ResourceLink` fields: `type='resource_link'`, `name: str` (required), `uri: str` (required), `title: str | None`, `description: str | None`, `mime_type: str | None` (alias `mimeType`), `size: int | None`, `icons: list[Icon] | None`, `annotations: Annotations | None`, `meta: dict[str, Any] | None` (alias `_meta`).
- `Annotations` fields: `audience: list[Literal['user', 'assistant']] | None`, `priority: float | None` (`0.0 <= priority <= 1.0`), `last_modified: str | None` (alias `lastModified`).
- `ImageContent(data="", mime_type="image/png")` (0-byte image) serializes and validates cleanly across all five revisions.
- `serialize_server_result("tools/call", revision, wire)` accepts `ImageContent`, `AudioContent`, `ResourceLink`, `_meta`, and `structuredContent` on **all five revisions** (including `2024-11-05` and `2025-03-26`), because `mcp_types` maps every pre-2026 revision to `_v2025_11_25`. It stamps `resultType: "complete"` only on `2026-07-28`. Therefore, the adapter itself must perform the `2024-11-05` / `2025-03-26` downgrade and tests must assert block types directly on legacy revisions.
- Negative checks: `video` blocks, MIME-less images/audio, nameless links, and URI-less links are all rejected with `ValidationError` on both `2025-11-25` and `2026-07-28`.

Sample serialized blocks (`by_alias=True, mode='json', exclude_none=True`):

```json
{"type": "image", "data": "+/8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/photos/a.png", "dev.vfs/version": 3}}
{"type": "image", "data": "", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/photos/empty.png"}}
{"type": "audio", "data": "+/8=", "mimeType": "audio/mpeg", "_meta": {"dev.vfs/path": "/audio/clip.mp3", "dev.vfs/version": 1}}
{"name": "日本語.mp4", "uri": "vfs:///a%20b/c%23d%3Fe%2520f/%C3%A9/%E6%97%A5%E6%9C%AC%E8%AA%9E.mp4", "description": "[binary /a b/c#d?e%20f/é/日本語.mp4 video/mp4 10485760B v2]", "mimeType": "video/mp4", "size": 10485760, "annotations": {"lastModified": "2026-12-10T12:34:56+00:00"}, "_meta": {"dev.vfs/path": "/a b/c#d?e%20f/é/日本語.mp4", "dev.vfs/version": 2, "dev.vfs/row": 0}, "type": "resource_link"}
```

## 2. `probes/uri_codec_prototype.py` & `probes/edge_cases_verify.py`

Commands:
- `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/probes/uri_codec_prototype.py`
- `timeout 20 uv run python agents/2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/probes/edge_cases_verify.py`

Key findings:

- Python's `urllib.parse.unquote('/a%ZZb')` silently returns `'/a%ZZb'` and `unquote('/a%2')` silently returns `'/a%2'`, proving explicit `%[0-9A-Fa-f]{2}` validation is mandatory before calling `unquote`.
- `vfs.paths.resolve_path` on `dev@4cfbc4a` normalizes `/..` → `/`, `/./a` → `/a`, `/a/../b` → `/b`, `/a//b` → `/a/b`, `/a/` → `/a`, `/ a /b` → `/a/b`, while rejecting `\x00` and `\n`. The URI decoder must therefore reject dot-segments (literal and `%2e`/`%2e%2e`), `%2f`/`%2F`, empty/trailing slash segments, and leading/trailing segment whitespace before passing to `Path` so two distinct URIs cannot silently traverse or alias.
- Round-trip verified on: `/`, `/a.txt`, `/a b/c#d?e%20f/é/日本語.png` → `vfs:///a%20b/c%23d%3Fe%2520f/%C3%A9/%E6%97%A5%E6%9C%AC%E8%AA%9E.png`, `/a b/#?%/é` → `vfs:///a%20b/%23%3F%25/%C3%A9`, case-sensitive paths, RFC 3986 sub-delims (`+ = & ; : @ ! $ ' ( ) * ,`), double-encoded literal `%2520` (single decode → `/a%20b`), 255-byte segments, 1024-byte ASCII paths, and 1024-byte 3-byte UTF-8 paths (`4 × 255B + 4 slashes = 1024B` → 3,070 URI chars, strictly inside the `6 + 3 * 1024 = 3,078`-char early length guard). Every encoded URI passes `mcp_types.ResourceLink(uri=..., name=...)`.
- Lowercase hex (`vfs:///%c3%a9/a%20b` → `/é/a b`) and unencoded RFC 3986 `pchar` sub-delims (`vfs:///dir/a:b@c+d=e...`) decode cleanly; NFD percent-encoded `vfs:///e%CC%81.txt` NFC-folds to `Path("/é.txt")`.
- All 39 rejection cases raised `ValueError`: empty string, `http:///a.txt`, `file:///etc/passwd`, `VFS:///a.txt`, `vfs:/a.txt`, `vfs://`, `vfs://evil/a.txt`, `vfs://localhost/a.txt`, `vfs://user@host/a.txt`, `?q=1`, `?`, `#frag`, `#`, `/..`, `/a/../b`, `/./a`, `/%2e%2e/a`, `/%2e/a`, `/a%2fb`, `/a%2Fb`, `vfs:////a`, `vfs:///a/`, `vfs:///%00`, `vfs:///%0A` (reports `Path contains control character: U+000A`), `vfs:///%7F`, `vfs:///%E2%80%AEa.txt`, `%`, `%2`, `%ZZ`, `%2G`, `%FF`, `%C0%AF`, `%ED%A0%80`, raw spaces, raw non-ASCII, raw newline, illegal unencoded ASCII (`[ ] < > " { } | \ ^ \``), leading whitespace `%20a`, >255B segment, >1024B path, and >3078-char DoS URI. Non-`str` inputs (`None`, `123`, `b"/a"`) raised `TypeError`.

## 3. `probes/render_placeholder_probe.py`

Command: `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/probes/render_placeholder_probe.py`

Key findings on `dev@4cfbc4a`:

- `render_placeholder` (`src/vfs/results/render.py:298-314`) formats `[binary <path> <mime> <size>B v<version>]`, substitutes `?` for `None` parts, collapses newlines to spaces, and replaces non-printable characters (`\x1b`) with `?`.
- Arrangements that ALREADY emit `render_placeholder(row)` for bytes-sourced rows:
  - `read` default (`projection=("content",)`): emits placeholder, then `content` rendering on next line if non-empty (including for `image/svg+xml` and `text/*` stored as bytes).
  - Any `read` / `stat` / `ls` / `glob` / `grep` / `search` projection containing `"data"`: emits placeholder in the `data` field/cell.
- Arrangements that DO NOT emit `render_placeholder(row)`:
  - `ls` default (path-only), `ls` table without `data`, `stat` default (without `data`), `read` block without `content`/`data`, `tree`, and `traverse` (`Graph`).
  - Therefore, on `TEXT_ONLY_REVISIONS` (`2024-11-05` and `2025-03-26`), `read` default and `data`-projected arrangements already display placeholders without extra text, whereas non-placeholder arrangements need fallback placeholder lines for suppressed audio/links before the text cut.

## 4. `probes/media_links_prototype.py` & `probes/edge_cases_verify.py`

Commands:
- `timeout 30 uv run python agents/2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/probes/media_links_prototype.py`
- `timeout 20 uv run python agents/2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/probes/edge_cases_verify.py`

Key findings:

- **10,000-image `ls` (2,969 kept rows)**: `base64.b64encode` spy called **8 times** (never on the remaining 2,961 kept or 7,031 cut rows); emitted 8 `ImageContent` (`+/8=` standard padded base64 for `b"\xfb\xff"`) and 64 `ResourceLink`; merged `data["vfs.elided"]` = `{"rows": 7031, "first": "/02969.png", "media": 2961, "links": 2897}`.
- **First-fit byte budget `[M+1, M, M, M, M-3, 4, 3]` (`M = 1 MiB`)**: `base64.b64encode` spy called **5 times**; admitted `/img_1.png`, `/img_2.png`, `/img_3.png`, `/img_4.png`, `/img_6.png` totalling exactly `4,194,304` raw bytes (4 MiB); linked `/img_0.png` (`M+1`) and `/img_5.png` (`4`); `elided = {"media": 2}`.
- **Mixed answer on `2025-06-18`, `2025-11-25`, `2026-07-28`**:
  - Skipped text file, unfetched-`data` PNG, unfetched-`mime_type` binary, `image/svg+xml` bytes, `text/csv` bytes, directory, and `/.vfs/trash/old.png`.
  - Admitted `Image/PNG; charset=binary` (case-folded base MIME, verbatim `mimeType` on wire), 0-byte `image/webp` (`data=""`), `AUDIO/MPEG; bitrate=128` (`AudioContent`), `/.vfs/run/2/stdout` PNG (`ImageContent`), and duplicate `/dup.gif` rows with `"dev.vfs/row": 14` and `"dev.vfs/row": 15`.
  - Emitted `ResourceLink` with `annotations.lastModified` for `video/mp4` and `image/tiff` (unsupported image); omitted fallback `ResourceLink` for `/.vfs/run/1/stdout` (`video/mp4`).
  - Validated cleanly via `serialize_server_result("tools/call", rev, wire)` on all three structured revisions.
- **Legacy downgrade (`2024-11-05` and `2025-03-26`)**: emitted only the 5 `ImageContent` blocks (with `meta=None`); suppressed `AudioContent` (`/clip.mp3`) and `ResourceLink` (`/movie.mp4`, `/scan.tiff`); validated cleanly with `structuredContent` absent.
- **Zero budgets (`media_blocks=0, links=0`)**: emitted 0 media/link blocks cleanly and recorded `elided = {"media": 6, "links": 7}`.
- **`Run` + `terminal_row`**: uncut stdout (`len(fitted.stdout) == len(run.stdout)`) admits `terminal_row` for inline media or `ResourceLink` (including when `cli` cleared `data` on an oversized/unsupported binary to bound memory); cut stdout (`len(fitted.stdout) < len(run.stdout)`) suppresses `terminal_row` attachment.
- **Worst-case wire frame arithmetic**: worst-case `TextContent` (196,608 B) + `structuredContent` (4,194,304 B) + base64 media payloads (5,592,440 B for 4 MiB raw across up to 8 blocks) + independent media/link metadata allowance (4,194,304 B) = `14,177,656` bytes (`13.52 MiB`), staying safely below the 16 MiB transport ceiling.
