"""Probe vfs:/// URI codec edge cases against RFC 3986, RFC 8089, and vfs.paths.Path."""

from __future__ import annotations

import re
from urllib.parse import quote, unquote

import mcp_types

from vfs.paths import MAX_PATH_LENGTH, MAX_SEGMENT_LENGTH, Path, resolve_path

SCHEME = "vfs"
PREFIX = "vfs:///"
_HEX_RE = re.compile(r"%([0-9A-Fa-f]{2})?")
_PERCENT_SLASH_RE = re.compile(r"%2[fF]")


def vfs_uri(path: str | Path) -> str:
    """Encode a canonical VFS path as a vfs:/// URI (RFC 3986, uppercase hex, slashes kept)."""
    if not isinstance(path, str):
        raise TypeError(f"path must be str or Path, got {type(path).__name__}")
    canonical = Path(path)
    # RFC 3986 unreserved + "/" kept unencoded; everything else UTF-8 percent-encoded uppercase.
    encoded = quote(str(canonical), safe="/", encoding="utf-8", errors="strict")
    return f"{SCHEME}://{encoded}"


def path_from_vfs_uri(uri: str, *, reject_dot_segments: bool = True, reject_encoded_slash: bool = True, reject_raw_non_ascii_or_space: bool = True) -> Path:
    """Decode a vfs:/// URI into a canonical vfs.paths.Path, strictly validating RFC 3986 syntax."""
    if not isinstance(uri, str):
        raise TypeError(f"uri must be str, got {type(uri).__name__}")
    # Early DoS length guard: at most 3x MAX_PATH_LENGTH for percent-encoding + len("vfs://")
    if len(uri) > len("vfs://") + 3 * MAX_PATH_LENGTH:
        raise ValueError(f"URI too long ({len(uri)} chars)")
    if not uri.startswith("vfs://"):
        raise ValueError(f"URI must use the 'vfs://' scheme with empty authority: {uri!r}")
    rest = uri[len("vfs://"):]
    if not rest.startswith("/"):
        raise ValueError(f"URI must have empty authority and absolute path ('vfs:///...'): {uri!r}")
    if "?" in rest or "#" in rest:
        raise ValueError(f"URI must not contain query ('?') or fragment ('#'): {uri!r}")
    if reject_raw_non_ascii_or_space:
        for ch in rest:
            code = ord(ch)
            if code <= 0x20 or code >= 0x7F:
                raise ValueError(f"URI contains unencoded character U+{code:04X}: {uri!r}")
    # Validate every '%' is followed by exactly two hex digits (urllib.parse.unquote leaves %ZZ alone!)
    for match in _HEX_RE.finditer(rest):
        if match.group(1) is None:
            raise ValueError(f"URI contains malformed percent-encoding: {uri!r}")
    if reject_encoded_slash and _PERCENT_SLASH_RE.search(rest):
        raise ValueError(f"URI must not contain percent-encoded slash ('%2F'): {uri!r}")
    # Reject empty segments (double slash) or raw dot-segments before decoding? Check segment-by-segment!
    raw_segments = rest.split("/")[1:] if rest != "/" else []
    if reject_dot_segments:
        for seg in raw_segments:
            if seg == "":
                raise ValueError(f"URI path must not contain empty segments or trailing slash: {uri!r}")
    try:
        decoded_segments = [unquote(seg, encoding="utf-8", errors="strict") for seg in raw_segments]
    except UnicodeDecodeError as exc:
        raise ValueError(f"URI contains invalid UTF-8 percent-encoding: {exc}") from exc
    if reject_dot_segments:
        for dseg in decoded_segments:
            if dseg in {".", ".."}:
                raise ValueError(f"URI path must not contain dot-segment {dseg!r}: {uri!r}")
            if dseg != dseg.strip():
                raise ValueError(f"URI path segment has leading/trailing whitespace: {uri!r}")
    decoded_path = "/" + "/".join(decoded_segments)
    resolved = resolve_path(decoded_path)
    if resolved.path is None:
        raise ValueError(resolved.error)
    # Verify NFC/canonical identity if strict? Let's test what resolve_path does on NFD vs NFC!
    return resolved.path


# 1. Check urllib.parse.unquote silent bug
print("urllib.parse.unquote('/a%ZZb') =", repr(unquote("/a%ZZb")))
print("urllib.parse.unquote('/a%2') =", repr(unquote("/a%2")))
print("urllib.parse.quote('/a b/c#d?e%20f/é/日本語.png', safe='/') =", repr(quote("/a b/c#d?e%20f/é/日本語.png", safe="/")))

# 2. Check round-trip cases
round_trip_paths = [
    "/",
    "/a.txt",
    "/a b/c#d?e%20f/é/日本語.png",
    "/a b/#?%/é",
    "/dir/file+plus=eq&amp;semi:colon@at!bang$dollar'quote(paren)*star,comma.txt",
    "/dir/file~tilde_under-dash.dot",
    "/CaseSensitive/File.PNG",
    "/%25double/literal%20percent",
    "/[brackets]/pipe|bar/back\\slash/caret^/grave`/brace{}/space here.bin",
    "/.vfs/trash/docs/a.pdf",
    "/" + "a" * MAX_SEGMENT_LENGTH,
    # Exact MAX_PATH_LENGTH path: 4 segments of 255 + 4 slashes = 1024 bytes!
    "/" + "/".join(["a" * 255, "b" * 255, "c" * 255, "d" * 255]),
]

print("\n--- Round-trip tests ---")
for p in round_trip_paths:
    canon = Path(p)
    u = vfs_uri(canon)
    back = path_from_vfs_uri(u)
    assert back == canon, f"Mismatch: {canon!r} -> {u!r} -> {back!r}"
    assert type(back) is Path
    # Also check mcp_types.ResourceLink accepts the encoded URI
    rl = mcp_types.ResourceLink(uri=u, name=canon.name or "/")
    assert str(rl.uri) == u
    preview = u if len(u) <= 90 else u[:60] + "..." + u[-20:]
    print(f"  OK len(path)={len(str(canon).encode())} len(uri)={len(u)} : {preview}")

# 3. Check lowercase hex accepted on decode
u_lower = "vfs:///%c3%a9/a%20b"
assert path_from_vfs_uri(u_lower) == Path("/é/a b")
print(f"\nLowercase hex decode OK: {u_lower!r} -> {path_from_vfs_uri(u_lower)!r}")

# 4. Check double encoding stays single-decoded
u_dbl = "vfs:///a%2520b"
assert path_from_vfs_uri(u_dbl) == Path("/a%20b")
print(f"Single-decode OK: {u_dbl!r} -> {path_from_vfs_uri(u_dbl)!r}")

# 5. Check NFD Unicode percent-encoded -> NFC by Path gate
# e + combining acute U+0301 = 0x65 0xCC 0x81
u_nfd = "vfs:///e%CC%81.txt"
p_nfd = path_from_vfs_uri(u_nfd)
print(f"NFD percent-encoded: {u_nfd!r} -> {p_nfd!r} (== Path('/é.txt'): {p_nfd == Path('/é.txt')})")

# 6. Rejection cases
reject_cases = [
    ("empty", ""),
    ("wrong_scheme_http", "http:///a.txt"),
    ("wrong_scheme_file", "file:///etc/passwd"),
    ("uppercase_scheme", "VFS:///a.txt"),
    ("missing_authority_slashes", "vfs:/a.txt"),
    ("no_leading_slash", "vfs://"),
    ("non_empty_authority", "vfs://evil/a.txt"),
    ("authority_localhost", "vfs://localhost/a.txt"),
    ("authority_userinfo", "vfs://user@host/a.txt"),
    ("query", "vfs:///a.txt?q=1"),
    ("empty_query", "vfs:///a.txt?"),
    ("fragment", "vfs:///a.txt#frag"),
    ("empty_fragment", "vfs:///a.txt#"),
    ("dot_parent", "vfs:///.."),
    ("dot_parent_mid", "vfs:///a/../b"),
    ("dot_self", "vfs:///./a"),
    ("encoded_dot_parent", "vfs:///%2e%2e/a"),
    ("encoded_dot_self", "vfs:///%2e/a"),
    ("encoded_slash_lower", "vfs:///a%2fb"),
    ("encoded_slash_upper", "vfs:///a%2Fb"),
    ("double_slash", "vfs:////a"),
    ("trailing_slash", "vfs:///a/"),
    ("nul_encoded", "vfs:///%00"),
    ("control_lf_encoded", "vfs:///%0A"),
    ("control_del_encoded", "vfs:///%7F"),
    ("bidi_override_encoded", "vfs:///%E2%80%AEa.txt"),
    ("malformed_pct_lone", "vfs:///a%"),
    ("malformed_pct_one_hex", "vfs:///a%2"),
    ("malformed_pct_zz", "vfs:///a%ZZ"),
    ("malformed_pct_2g", "vfs:///a%2G"),
    ("invalid_utf8_ff", "vfs:///%FF"),
    ("invalid_utf8_overlong", "vfs:///%C0%AF"),
    ("invalid_utf8_surrogate", "vfs:///%ED%A0%80"),
    ("raw_space", "vfs:///a b"),
    ("raw_non_ascii", "vfs:///é"),
    ("raw_newline", "vfs:///a\nb"),
    ("leading_ws_segment", "vfs:///%20a"),
    ("overlong_segment", "vfs:///" + "a" * (MAX_SEGMENT_LENGTH + 1)),
    ("overlong_path", "vfs:///" + "/".join(["a" * 200] * 6)),
    ("overlong_uri_dos", "vfs:///" + "%61" * (MAX_PATH_LENGTH + 1)),
]

print("\n--- Rejection tests ---")
for label, bad in reject_cases:
    try:
        res = path_from_vfs_uri(bad)
        print(f"  UNEXPECTED ACCEPT [{label}]: {bad!r} -> {res!r}")
    except ValueError as exc:
        print(f"  REJECTED [{label}]: {exc}")

# 7. Compare what Path() alone would accept for dot segments & double slashes if not rejected by codec
print("\n--- What vfs.paths.Path() does on non-canonical inputs ---")
for raw in ["/..", "/./a", "/a/../b", "/a//b", "/a/", "/ a /b", "/\x00", "/a\nb"]:
    r = resolve_path(raw)
    print(f"  resolve_path({raw!r}) -> path={r.path!r}, error={r.error!r}")
