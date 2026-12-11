"""Tests for the canonical ``vfs:///`` URI codec in ``vfs.mcp.uri``."""

from __future__ import annotations

import unicodedata
from typing import Any

import mcp_types
import pytest

from vfs.mcp.uri import VFS_URI_PREFIX, VFS_URI_SCHEME, path_from_vfs_uri, vfs_uri
from vfs.paths import MAX_PATH_LENGTH, ROOT, Path


def test_vfs_uri_round_trips_canonical_and_special_paths() -> None:
    assert VFS_URI_SCHEME == "vfs"
    assert VFS_URI_PREFIX == "vfs:///"
    assert vfs_uri("/") == "vfs:///"
    assert path_from_vfs_uri("vfs:///") is ROOT

    special = "/a b/c#d?e%20f/é/日本語.png"
    encoded = vfs_uri(special)
    assert encoded == "vfs:///a%20b/c%23d%3Fe%2520f/%C3%A9/%E6%97%A5%E6%9C%AC%E8%AA%9E.png"
    decoded = path_from_vfs_uri(encoded)
    assert type(decoded) is Path and str(decoded) == special

    # Single decode only: %2520 decodes to literal %20, never a space.
    double = path_from_vfs_uri("vfs:///a%2520b")
    assert type(double) is Path and str(double) == "/a%20b"

    # Lowercase hex accepted on decode; NFD percent-encoded folds to NFC Path.
    assert str(path_from_vfs_uri("vfs:///%c3%a9")) == "/é"
    nfd_bytes = unicodedata.normalize("NFD", "é").encode("utf-8")
    nfd_uri = "vfs:///" + "".join(f"%{b:02X}" for b in nfd_bytes)
    assert str(path_from_vfs_uri(nfd_uri)) == "/é"

    # RFC 3986 sub-delims, ':' and '@' are encoded on produce and accepted both forms on decode.
    delim_path = "/a!$&'()*+,;=:@b"
    delim_uri = vfs_uri(delim_path)
    assert path_from_vfs_uri(delim_uri) == Path(delim_path)
    assert path_from_vfs_uri("vfs://" + delim_path) == Path(delim_path)

    # Case sensitivity preserved.
    assert path_from_vfs_uri(vfs_uri("/ReadMe.MD")) == Path("/ReadMe.MD")

    # Max 255-byte segment and 1,024-byte CJK path (3,070 URI chars) round-trip and pass ResourceLink.
    seg_255 = "/" + "a" * 255
    assert path_from_vfs_uri(vfs_uri(seg_255)) == Path(seg_255)

    # Four 255-byte CJK segments (85 chars * 3 = 255 bytes each) -> 4 * 256 = 1,024 UTF-8 bytes.
    cjk_seg = "日" * 85
    cjk_path = "/" + "/".join([cjk_seg] * 4)
    assert len(cjk_path.encode("utf-8")) == MAX_PATH_LENGTH
    cjk_uri = vfs_uri(cjk_path)
    assert len(cjk_uri) == 3_070
    assert path_from_vfs_uri(cjk_uri) == Path(cjk_path)

    for sample in ("/", "/a.txt", special, "/a b/#?%/é", cjk_path):
        uri = vfs_uri(sample)
        assert path_from_vfs_uri(uri) == Path(sample)
        link = mcp_types.ResourceLink(uri=uri, name=Path(sample).name or "root")
        assert link.uri == uri


@pytest.mark.parametrize(
    "bad_uri",
    [
        "",
        "http:///a",
        "file:///etc/passwd",
        "VFS:///a",
        "vfs:/a",
        "vfs://",
        "vfs://evil/a",
        "vfs://localhost/a",
        "vfs://user@host/a",
        "vfs:///a?q=1",
        "vfs:///a?",
        "vfs:///a#frag",
        "vfs:///a#",
        "vfs:///..",
        "vfs:///a/../b",
        "vfs:///./a",
        "vfs:///%2e%2e/a",
        "vfs:///%2e/a",
        "vfs:///a%2fb",
        "vfs:///a%2Fb",
        "vfs:////a",
        "vfs:///a//b",
        "vfs:///a/",
        "vfs:///%00",
        "vfs:///%0A",
        "vfs:///%7F",
        "vfs:///%E2%80%AEa",
        "vfs:///%",
        "vfs:///%2",
        "vfs:///%ZZ",
        "vfs:///%2G",
        "vfs:///%FF",
        "vfs:///%C0%AF",
        "vfs:///%ED%A0%80",
        "vfs:///a b",
        "vfs:///é",
        "vfs:///a\nb",
        "vfs:///a\n",
        "vfs:///\n",
        "vfs:///a[b]",
        "vfs:///a<b>",
        'vfs:///a"b',
        "vfs:///a{b}",
        "vfs:///a|b",
        "vfs:///a\\b",
        "vfs:///a^b",
        "vfs:///a`b",
        "vfs:///%20a",
        "vfs:///a%20",
        "vfs:///" + "a" * 256,
        "vfs:///" + "/".join(["a" * 255] * 4) + "/x",
        "vfs:///" + "a" * 3_100,
    ],
)
def test_path_from_vfs_uri_rejects_malformed_and_unsafe_uris(bad_uri: str) -> None:
    with pytest.raises(ValueError):
        path_from_vfs_uri(bad_uri)


@pytest.mark.parametrize("bad_value", [None, 123, b"/a", ["/a"]])
def test_uri_codec_rejects_non_string_inputs(bad_value: Any) -> None:
    with pytest.raises(TypeError):
        vfs_uri(bad_value)
    with pytest.raises(TypeError):
        path_from_vfs_uri(bad_value)
