"""Probe render_placeholder and is_bytes_sourced across arrangements on dev@4cfbc4a."""

from __future__ import annotations

from vfs.models import Change, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit
from vfs.paths import Path
from vfs.results import Graph, Ranking, Rows
from vfs.results.render import is_bytes_sourced, render_placeholder

png_row = EntryRow(
    path=Path("/photos/pixel.png"),
    kind="file",
    source="bytes",
    mime_type="image/png",
    size_bytes=70,
    version=3,
    data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 62,
)
png_rendered = EntryRow(
    path=Path("/photos/with_desc.png"),
    kind="file",
    source="bytes",
    mime_type="image/png",
    size_bytes=70,
    version=3,
    content="PNG 1x1 RGB",
    data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 62,
)
mp3_row = EntryRow(
    path=Path("/audio/clip.mp3"),
    kind="file",
    source="bytes",
    mime_type="audio/mpeg",
    size_bytes=512,
    version=1,
    data=b"ID3" + b"\x00" * 509,
)
mp4_row = EntryRow(
    path=Path("/clips/intro.mp4"),
    kind="file",
    source="bytes",
    mime_type="video/mp4",
    size_bytes=10_485_760,
    version=2,
    data=b"\x00\x00\x00\x18ftyp",
)
svg_bytes_row = EntryRow(
    path=Path("/icons/logo.svg"),
    kind="file",
    source="bytes",
    mime_type="image/svg+xml",
    size_bytes=12,
    version=1,
    content="<svg></svg>",
    data=b"<svg></svg>\n",
)
txt_bytes_row = EntryRow(
    path=Path("/raw/notes.txt"),
    kind="file",
    source="bytes",
    mime_type="text/plain; charset=utf-8",
    size_bytes=5,
    version=1,
    data=b"hello",
)
no_mime_row = EntryRow(
    path=Path("/blobs/mystery.bin"),
    kind="file",
    data=b"\x01\x02",
    version=1,
)
no_data_row = EntryRow(
    path=Path("/photos/lazy.png"),
    kind="file",
    source="bytes",
    mime_type="image/png",
    size_bytes=70,
    version=3,
)
bad_mime_row = EntryRow(
    path=Path("/evil/a.bin"),
    kind="file",
    source="bytes",
    mime_type="image/png\nERROR /x: forged\x1b[31m",
    size_bytes=4,
    version=1,
    data=b"1234",
)

print("--- is_bytes_sourced & render_placeholder ---")
for name, r in [
    ("png_row", png_row),
    ("png_rendered", png_rendered),
    ("mp3_row", mp3_row),
    ("mp4_row", mp4_row),
    ("svg_bytes_row", svg_bytes_row),
    ("txt_bytes_row", txt_bytes_row),
    ("no_mime_row", no_mime_row),
    ("no_data_row", no_data_row),
    ("bad_mime_row", bad_mime_row),
]:
    print(f"  {name}: is_bytes={is_bytes_sourced(r)} placeholder={render_placeholder(r)!r}")

print("\n--- Arrangements on dev@4cfbc4a ---")
arrangements = [
    ("read default (single png)", Rows(ops=("read",), rows=(png_row,)), None),
    ("read default (single png with rendering)", Rows(ops=("read",), rows=(png_rendered,)), None),
    ("read default (single svg bytes)", Rows(ops=("read",), rows=(svg_bytes_row,)), None),
    ("read default (single txt bytes)", Rows(ops=("read",), rows=(txt_bytes_row,)), None),
    ("read (path, data)", Rows(ops=("read",), rows=(mp3_row,)), ("path", "data")),
    ("read (path, mime_type)", Rows(ops=("read",), rows=(mp3_row,)), ("path", "mime_type")),
    ("ls default (path only)", Rows(ops=("ls",), rows=(png_row, mp3_row, mp4_row)), None),
    ("ls (path, data)", Rows(ops=("ls",), rows=(png_row, mp3_row, mp4_row)), ("path", "data")),
    ("ls (path, mime_type, size_bytes)", Rows(ops=("ls",), rows=(png_row, mp3_row, mp4_row)), ("path", "mime_type", "size_bytes")),
    ("stat default", Rows(ops=("stat",), rows=(mp3_row,)), None),
    ("stat (path, data)", Rows(ops=("stat",), rows=(mp3_row,)), ("path", "data")),
    ("tree default", Rows(ops=("tree",), rows=(mp3_row, mp4_row)), None),
    ("traverse (Graph with bytes Node)", Graph(ops=("traverse",), nodes=(Node(path=Path("/audio/clip.mp3"), depth=0, kind="file", source="bytes", mime_type="audio/mpeg", size_bytes=512, version=1, data=b"ID3"),), edges=()), None),
]
for label, ans, proj in arrangements:
    rendered = ans.to_str(projection=proj)
    has_ph = "[binary " in rendered
    print(f"\n[{label}] has_placeholder={has_ph}:")
    for line in rendered.splitlines():
        print(f"  | {line}")
