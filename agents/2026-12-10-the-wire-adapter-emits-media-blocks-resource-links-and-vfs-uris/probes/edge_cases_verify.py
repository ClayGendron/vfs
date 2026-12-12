"""Verify refined URI codec (RFC 3986 pchar, max UTF-8 length), legacy fallback placeholders, and Run terminal_row."""

from __future__ import annotations

import base64
import re
from urllib.parse import quote, unquote

import mcp_types
from mcp_types.methods import serialize_server_result

from vfs.models import EntryRow
from vfs.paths import MAX_PATH_LENGTH, Path, resolve_path, validate_path
from vfs.results.execution import Run, fit_run
from vfs.results.render import is_bytes_sourced, render_placeholder

# RFC 3986 pchar without pct-encoded (validated separately) plus "/":
# unreserved = A-Za-z0-9-._~
# sub-delims = !$&'()*+,;=
# extra pchar = : @
# path delimiter = /
# percent introducer = %
_URI_PATH_ALLOWED_RE = re.compile(r"^[A-Za-z0-9\-._~!$&'()*+,;=:@/%]+$")
_PCT_RE = re.compile(r"%([0-9A-Fa-f]{2})?")
_PCT_SLASH_RE = re.compile(r"%2[fF]")
_VFS_PREFIX = "vfs://"
_MAX_URI_LENGTH = len(_VFS_PREFIX) + 3 * MAX_PATH_LENGTH  # 6 + 3072 = 3078


def vfs_uri(path: str | Path) -> str:
    if not isinstance(path, str):
        raise TypeError(f"path must be str or Path, got {type(path).__name__}")
    canonical = Path(path)
    return _VFS_PREFIX + quote(str(canonical), safe="/", encoding="utf-8", errors="strict")


def path_from_vfs_uri(uri: str) -> Path:
    if not isinstance(uri, str):
        raise TypeError(f"uri must be str, got {type(uri).__name__}")
    if len(uri) > _MAX_URI_LENGTH:
        raise ValueError(f"URI too long ({len(uri)} chars; max {_MAX_URI_LENGTH})")
    if not uri.startswith("vfs:///"):
        raise ValueError(f"URI must start with 'vfs:///' (empty authority, absolute path): {uri!r}")
    raw_path = uri[len(_VFS_PREFIX) :]  # starts with "/"
    if "?" in raw_path or "#" in raw_path:
        raise ValueError(f"URI must not contain query or fragment delimiters: {uri!r}")
    if not _URI_PATH_ALLOWED_RE.match(raw_path):
        raise ValueError(f"URI path contains character outside RFC 3986 pchar '/': {uri!r}")
    for m in _PCT_RE.finditer(raw_path):
        if m.group(1) is None:
            raise ValueError(f"URI contains malformed percent-escape: {uri!r}")
    if _PCT_SLASH_RE.search(raw_path):
        raise ValueError(f"URI must not contain percent-encoded slash ('%2F'): {uri!r}")
    if raw_path == "/":
        return Path("/")
    raw_segments = raw_path.split("/")[1:]
    if any(seg == "" for seg in raw_segments):
        raise ValueError(f"URI path must not contain empty segments or trailing slash: {uri!r}")
    try:
        decoded_segments = [unquote(seg, encoding="utf-8", errors="strict") for seg in raw_segments]
    except UnicodeDecodeError as exc:
        raise ValueError(f"URI contains invalid UTF-8 percent-encoding: {exc}") from exc
    for seg in decoded_segments:
        if seg in {".", ".."}:
            raise ValueError(f"URI path must not contain dot-segment {seg!r}: {uri!r}")
    decoded_path = "/" + "/".join(decoded_segments)
    ok, reason = validate_path(decoded_path)
    if not ok:
        raise ValueError(reason)
    if any(seg != seg.strip() for seg in decoded_segments):
        raise ValueError(f"URI path segment has leading or trailing whitespace: {uri!r}")
    resolved = resolve_path(decoded_path)
    assert resolved.path is not None
    return resolved.path


# 1. Worst-case 1024-byte non-ASCII path (5 segments of 3-byte Japanese chars, total exactly 1024 UTF-8 bytes)
# 4 segments of 85 chars (255 bytes each) = 1020 bytes + 4 slashes = 1024 bytes!
max_utf8_path = "/" + "/".join(["日" * 85, "本" * 85, "語" * 85, "文" * 85])
# Wait: 4 * 255 + 4 = 1024 bytes!
assert len(max_utf8_path.encode("utf-8")) == 1024
max_uri = vfs_uri(max_utf8_path)
print(f"Max UTF-8 path bytes={len(max_utf8_path.encode('utf-8'))}, URI chars={len(max_uri)}, guard={_MAX_URI_LENGTH}")
assert len(max_uri) <= _MAX_URI_LENGTH
assert path_from_vfs_uri(max_uri) == Path(max_utf8_path)

# 2. RFC 3986 sub-delims / ':' / '@' accepted unencoded on decode, percent-encoded on encode
p_sub = Path("/dir/a:b@c+d=e&f!g$h'i(j)k*l,m;n.txt")
u_sub = vfs_uri(p_sub)
assert path_from_vfs_uri(u_sub) == p_sub
assert path_from_vfs_uri("vfs:///dir/a:b@c+d=e&f!g$h'i(j)k*l,m;n.txt") == p_sub
print(f"RFC 3986 pchar decode accepted unencoded sub-delims: OK (canonical: {u_sub})")

# 3. Illegal unencoded RFC 3986 chars rejected
for bad_ch in ["[", "]", "<", ">", '"', "{", "}", "|", "\\", "^", "`", " "]:
    bad_u = f"vfs:///a{bad_ch}b"
    try:
        path_from_vfs_uri(bad_u)
        raise AssertionError(f"Should have rejected {bad_u!r}")
    except ValueError:
        pass
print("Non-pchar unencoded ASCII characters rejected: OK")

# 4. Encoded LF gives kernel control-char message (not whitespace message)
try:
    path_from_vfs_uri("vfs:///%0A")
except ValueError as e:
    print(f"vfs:///%0A error: {e}")
    assert "control character" in str(e)

# 5. Type checks
for bad_val in (None, 123, b"/a"):
    try:
        vfs_uri(bad_val)  # type: ignore[arg-type]
        raise AssertionError("expected TypeError")
    except TypeError:
        pass
    try:
        path_from_vfs_uri(bad_val)  # type: ignore[arg-type]
        raise AssertionError("expected TypeError")
    except TypeError:
        pass
print("TypeError checks on non-str inputs: OK")

# 6. Run + terminal_row prototype
png_row = EntryRow(
    path=Path("/photos/pixel.png"),
    kind="file",
    source="bytes",
    mime_type="image/png",
    size_bytes=2,
    version=3,
    data=b"\xfb\xff",
)
oversize_mp4_row = EntryRow(
    path=Path("/clips/big.mp4"),
    kind="file",
    source="bytes",
    mime_type="video/mp4",
    size_bytes=50_000_000,
    version=1,
    # cli cleared data and removed "data" from populated to bound memory!
)
assert "data" not in oversize_mp4_row.populated
assert is_bytes_sourced(oversize_mp4_row)

# Uncut stdout -> terminal_row shown
run_ok = Run(ops=("cli",), stdout=render_placeholder(png_row) + "\n", exit_code=0, statuses=((0,),))
fitted_ok = fit_run(run_ok, budget=32_768, max_errors=100)
assert len(fitted_ok.stdout) == len(run_ok.stdout)
print(f"Run terminal PNG shown={len(fitted_ok.stdout) == len(run_ok.stdout)}, text={fitted_ok.text!r}")

# Cut stdout -> terminal_row NOT shown
prefix = "line\n" * 8000
run_cut = Run(ops=("cli",), stdout=prefix + render_placeholder(png_row) + "\n", exit_code=0, statuses=((0,),))
fitted_cut = fit_run(run_cut, budget=32_768, max_errors=100)
assert len(fitted_cut.stdout) < len(run_cut.stdout)
print(f"Run cut stdout -> terminal PNG shown={len(fitted_cut.stdout) == len(run_cut.stdout)} (stdout kept {len(fitted_cut.stdout)}/{len(run_cut.stdout)})")

# Oversize/unsupported terminal_row with data cleared -> qualifies for ResourceLink on structured revisions!
link_mp4 = mcp_types.ResourceLink(
    uri=vfs_uri(oversize_mp4_row.path),
    name=oversize_mp4_row.path.name,
    description=render_placeholder(oversize_mp4_row),
    mime_type=oversize_mp4_row.mime_type,
    size=oversize_mp4_row.size_bytes,
    meta={"dev.vfs/path": str(oversize_mp4_row.path), "dev.vfs/version": oversize_mp4_row.version},
)
reply_mp4 = mcp_types.CallToolResult(
    content=[mcp_types.TextContent(text=render_placeholder(oversize_mp4_row)), link_mp4],
    structured_content=run_ok.to_payload(max_errors=100),
    is_error=False,
)
for rev in ("2025-06-18", "2025-11-25", "2026-07-28"):
    out = serialize_server_result("tools/call", rev, reply_mp4.model_dump(by_alias=True, mode="json", exclude_none=True))
    assert [b["type"] for b in out["content"]] == ["text", "resource_link"]
print("Run terminal_row (data cleared) -> ResourceLink validated on all 3 structured revisions: OK")

# 7. Check worst-case wire size arithmetic
max_text_bytes = 32_768 * 6  # worst-case \u0001 JSON escaping
max_structured = 4 << 20
max_b64 = ((4 << 20) // 3 + 1) * 4 + 8 * 4  # 8 blocks splitting 4 MiB raw
max_meta = 4 << 20
total_bytes = max_text_bytes + max_structured + max_b64 + max_meta
print(f"Worst-case frame: text={max_text_bytes:,} + structured={max_structured:,} + b64={max_b64:,} + meta={max_meta:,} = {total_bytes:,} bytes ({total_bytes / (1<<20):.2f} MiB < 16 MiB)")
assert total_bytes < (16 << 20)
