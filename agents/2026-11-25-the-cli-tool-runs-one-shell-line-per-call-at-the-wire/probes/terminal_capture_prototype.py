"""Prototype task-local terminal image capture reusing OpenFileCache's single authorized read."""

from __future__ import annotations

import asyncio
import base64
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.models.entry import EntryRow
from vfs.results.render import is_bytes_sourced, render_placeholder
from vfs.shell.host_components import _BODY

PNG_68 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDATx\x9cc`\x00"
    b"\x02\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

TERMINAL_COLUMNS = _BODY | frozenset({"path", "kind", "source", "mime_type", "size_bytes", "version", "vid"})


@dataclass
class TerminalCapture:
    """Task-local per-call capture for one terminal file open."""

    max_bytes: int
    opens: dict[str, EntryRow] = field(default_factory=dict)
    completed: tuple[str, int, int] | None = None  # (open_key, stdout_start, stdout_end)
    final_row: EntryRow | None = None

    def record_open(self, open_key: str, row: EntryRow) -> None:
        if row.source != "bytes":
            return
        if row.data is not None and len(row.data) <= self.max_bytes:
            self.opens[open_key] = row
        else:
            # Keep authorized metadata only, stripping data from value and mask.
            self.opens[open_key] = row.without_bytes()

    def discard_open(self, open_key: str) -> None:
        self.opens.pop(open_key, None)

    def finalize(self, raw_stdout: bytes, span: tuple[str, int, int] | None) -> tuple[str, EntryRow | None]:
        """Decode raw stdout, substituting the placeholder for the verified terminal span."""
        if span is None:
            return raw_stdout.decode(errors="replace"), None
        open_key, start, end = span
        row = self.opens.get(open_key)
        if row is None or not is_bytes_sourced(row):
            return raw_stdout.decode(errors="replace"), None
        if not (0 <= start <= end == len(raw_stdout)):
            return raw_stdout.decode(errors="replace"), None
        expected_len = len(row.data) if row.data is not None else row.size_bytes
        if expected_len is None or (end - start) != expected_len:
            return raw_stdout.decode(errors="replace"), None
        if row.data is not None and raw_stdout[start:end] != row.data:
            return raw_stdout.decode(errors="replace"), None
        prefix = raw_stdout[:start].decode(errors="replace")
        placeholder = render_placeholder(row)
        sep = "" if (not prefix or prefix.endswith("\n")) else "\n"
        self.final_row = row
        return f"{prefix}{sep}{placeholder}\n", row


_CAPTURE: ContextVar[TerminalCapture | None] = ContextVar("probe.terminal_capture", default=None)


async def main() -> None:
    alice = Authority.on_behalf_of({Principal("alice")}, actor=Principal("mcp", "service"))
    fs = AsyncVirtualFileSystem()
    try:
        await fs.grant("/", "alice", "read_write", authority=Authority.system())
        assert (await fs.mkdir("/notes", authority=alice)).success
        assert (await fs.write(path="/notes/pixel.png", data=PNG_68, authority=alice)).success

        read_count = 0
        orig_read = fs.read

        async def counting_read(*a: Any, **kw: Any) -> Any:
            nonlocal read_count
            read_count += 1
            return await orig_read(*a, **kw)

        fs.read = counting_read  # type: ignore[method-assign]

        # 1. Exact 68-byte limit -> retains row with data in ONE read, immune to subsequent replacement!
        cap = TerminalCapture(max_bytes=68)
        tok = _CAPTURE.set(cap)
        try:
            res = await fs.read("/notes/pixel.png", columns=TERMINAL_COLUMNS, authority=alice)
            assert res.success and len(res.rows) == 1
            row_v1 = res.rows[0]
            cap.record_open("0#1", row_v1)
            # Mutate the file AFTER the open returned to simulate concurrent replacement (TOCTOU)
            assert (await fs.write(path="/notes/pixel.png", data=b"\x89PNG-REPLACED", authority=alice)).success
            raw_stdout = b"prefix line\n" + PNG_68
            rendered_stdout, captured = cap.finalize(raw_stdout, ("0#1", len(b"prefix line\n"), len(raw_stdout)))
        finally:
            _CAPTURE.reset(tok)

        assert read_count == 1
        assert captured is not None and captured.version == 1 and captured.data == PNG_68
        assert captured.vid is not None and len(captured.vid) == 20
        assert "data" in captured.populated and "vid" in captured.populated
        b64 = base64.b64encode(captured.data).decode("ascii")
        assert base64.b64decode(b64, validate=True) == PNG_68
        print("=== 1. Exact 68-byte limit (post-open replacement immunity) ===")
        print(f"  read_count={read_count} version={captured.version} vid={captured.vid} len(data)={len(captured.data)}")
        print(f"  mime_type={captured.mime_type!r} size_bytes={captured.size_bytes} rendered_stdout={rendered_stdout!r}")

        # 2. 67-byte limit -> metadata-only fallback (data=None, 'data' not in populated), still 1 read
        read_count = 0
        assert (await fs.write(path="/notes/pixel2.png", data=PNG_68, authority=alice)).success
        cap2 = TerminalCapture(max_bytes=67)
        tok2 = _CAPTURE.set(cap2)
        try:
            res2 = await fs.read("/notes/pixel2.png", columns=TERMINAL_COLUMNS, authority=alice)
            cap2.record_open("0#1", res2.rows[0])
            rendered2, captured2 = cap2.finalize(PNG_68, ("0#1", 0, len(PNG_68)))
        finally:
            _CAPTURE.reset(tok2)
        assert read_count == 1
        assert captured2 is not None and captured2.data is None and "data" not in captured2.populated
        assert captured2.mime_type == "image/png" and captured2.size_bytes == 68
        print("=== 2. 67-byte limit (metadata-only fallback) ===")
        print(f"  read_count={read_count} data={captured2.data} populated={sorted(captured2.populated)}")
        print(f"  rendered_stdout={rendered2!r}")

        # 3. Interleaved/mismatching span -> falls back cleanly to replacement-decoded stdout
        fallback_out, captured3 = cap.finalize(PNG_68 + b"trailing", ("0#1", 0, len(PNG_68)))
        assert captured3 is None and fallback_out.endswith("trailing")
        print("=== 3. Non-terminal span fallback ===")
        print(f"  captured={captured3} fallback_tail={fallback_out[-12:]!r}")

        # 4. Text file -> record_open ignores source='text', plain stdout preserved
        assert (await fs.write(path="/notes/plain.txt", content="hello\n", authority=alice)).success
        res_txt = await fs.read("/notes/plain.txt", columns=TERMINAL_COLUMNS, authority=alice)
        cap4 = TerminalCapture(max_bytes=1024)
        cap4.record_open("0#1", res_txt.rows[0])
        out4, captured4 = cap4.finalize(b"hello\n", ("0#1", 0, 6))
        assert captured4 is None and out4 == "hello\n"
        print("=== 4. Text file retains plain stdout ===")
        print(f"  source={res_txt.rows[0].source!r} captured={captured4} out={out4!r}")
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
