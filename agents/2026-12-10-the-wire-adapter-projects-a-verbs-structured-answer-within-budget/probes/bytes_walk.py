"""Probe current behavior on bytes outside EntryRow.data and benchmark byte-safe sanitization."""

from __future__ import annotations

import base64
import json
import time
from typing import Any

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.result_errors import ErrorKind, ResultError, Severity
from vfs.results import Outcome, Ranking, Rows, Run


def probe_current_behavior() -> None:
    print("=== Current to_payload() behavior on bytes outside EntryRow.data ===")
    cases: list[tuple[str, Outcome]] = [
        (
            "error.data with UTF-8 bytes b'abc'",
            Outcome(ops=("read",), errors=[ResultError(kind=ErrorKind.internal, message="err", data={"raw": b"abc"})]),
        ),
        (
            "error.data with non-UTF-8 bytes b'\\xff\\xfe'",
            Outcome(ops=("read",), errors=[ResultError(kind=ErrorKind.internal, message="err", data={"raw": b"\xff\xfe"})]),
        ),
        (
            "error.data with nested bytes in list/tuple/dict",
            Outcome(
                ops=("read",),
                errors=[ResultError(kind=ErrorKind.internal, message="err", data={"a": [{"b": (b"\xff\xfe", b"ok")}]})],
            ),
        ),
        (
            "error.data with bytearray(b'\\xff\\xfe')",
            Outcome(ops=("read",), errors=[ResultError(kind=ErrorKind.internal, message="err", data={"buf": bytearray(b"\xff\xfe")})]),
        ),
        (
            "error.data with memoryview(b'\\xff\\xfe')",
            Outcome(ops=("read",), errors=[ResultError(kind=ErrorKind.internal, message="err", data={"mv": memoryview(b"\xff\xfe")})]),
        ),
        (
            "extra field with UTF-8 bytes b'abc'",
            Outcome(ops=("read",), extra_bin=b"abc"),  # type: ignore[call-arg]
        ),
        (
            "extra field with non-UTF-8 bytes b'\\xff\\xfe'",
            Outcome(ops=("read",), extra_bin=b"\xff\xfe"),  # type: ignore[call-arg]
        ),
        (
            "extra field with bytearray(b'\\x80\\x81')",
            Outcome(ops=("read",), extra_buf=bytearray(b"\x80\x81")),  # type: ignore[call-arg]
        ),
        (
            "Ranking.legs with non-UTF-8 bytes",
            Ranking(ops=("search",), legs={"raw": b"\xff\xfe"}),
        ),
        (
            "Run extra with non-UTF-8 bytes",
            Run(ops=("cli",), raw_blob=b"\xff\xfe"),  # type: ignore[call-arg]
        ),
    ]

    for label, ans in cases:
        for inc in (False, True):
            try:
                p = ans.to_payload(include_bytes=inc)
                print(f"  [{label}] include_bytes={inc} -> OK: {p}")
            except Exception as exc:
                print(f"  [{label}] include_bytes={inc} -> RAISED {type(exc).__name__}: {exc}")


def sanitize_bytes(value: Any, *, include_bytes: bool) -> Any:
    """Walk arbitrary JSON-like containers replacing bytes/bytearray/memoryview."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value) if not isinstance(value, bytes) else value
        if include_bytes:
            return base64.urlsafe_b64encode(raw).decode("ascii")
        return f"[bytes {len(raw)}B]"
    if isinstance(value, dict):
        changed = False
        out: dict[Any, Any] = {}
        for k, v in value.items():
            nv = sanitize_bytes(v, include_bytes=include_bytes)
            if nv is not v:
                changed = True
            out[k] = nv
        return out if changed else value
    if isinstance(value, list):
        out_l = [sanitize_bytes(v, include_bytes=include_bytes) for v in value]
        return out_l if any(nv is not ov for nv, ov in zip(out_l, value, strict=True)) else value
    if isinstance(value, tuple):
        out_t = tuple(sanitize_bytes(v, include_bytes=include_bytes) for v in value)
        return out_t if any(nv is not ov for nv, ov in zip(out_t, value, strict=True)) else value
    return value


def probe_walk_prototype_and_perf() -> None:
    print("\n=== Prototype byte-safe walk: edge cases ===")
    sample = {
        "utf8": b"abc",
        "non_utf8": b"\xff\xfe",
        "empty": b"",
        "ba": bytearray(b"\xfb\xff"),
        "mv": memoryview(b"\xfb\xff"),
        "nested": [{"t": (b"\x00\x01", "keep", 42, None, True)}],
    }
    print("  include_bytes=False:", json.dumps(sanitize_bytes(sample, include_bytes=False)))
    print("  include_bytes=True: ", json.dumps(sanitize_bytes(sample, include_bytes=True)))

    # Check raw media-bearing MCP block in extra (e.g. vfs.blocks)
    raw_blocks = {
        "0": {"type": "image", "data": "iVBORw0KGgo=", "mimeType": "image/png"},
        "1": {"type": "audio", "data": "UklGRg==", "mimeType": "audio/wav"},
        "2": {"type": "resource", "resource": {"uri": "x://a", "blob": "AAAA", "mimeType": "application/pdf"}},
        "3": {"type": "text", "text": "hello"},
        "4": {"type": "custom", "blob": "BBBB", "nested": {"data": "CCCC"}},
    }
    print("  raw_blocks keys:", list(raw_blocks.keys()))

    # Benchmark: 100 rolled errors + extras, clean vs dirty
    clean_errors = [
        ResultError(
            kind=ErrorKind.permission_denied,
            path=Path(f"/dir/file_{i:04d}.txt"),
            message="Permission denied",
            severity=Severity.warning,
            data={"detail_id": i, "tags": ["a", "b"]},
        )
        for i in range(100)
    ]
    t0 = time.perf_counter()
    for _ in range(100):
        _ = [sanitize_bytes(e.data, include_bytes=False) for e in clean_errors]
    dt_clean = (time.perf_counter() - t0) * 10  # ms per call (100 calls -> *10 ms)
    print(f"\n=== Walk cost on 100 errors (no bytes): {dt_clean:.3f} ms/call ===")

    # Check 10,000 rows without bytes in extras
    rows = tuple(EntryRow(path=Path(f"/f/{i:05d}.txt"), kind="file", size_bytes=i) for i in range(10_000))
    ans = Rows[EntryRow](ops=("ls",), rows=rows, errors=clean_errors)
    t1 = time.perf_counter()
    _ = ans._without_bytes()
    dt_rows = (time.perf_counter() - t1) * 1000
    print(f"=== Rows._without_bytes() on 10,000 clean rows: {dt_rows:.3f} ms ===")


if __name__ == "__main__":
    probe_current_behavior()
    probe_walk_prototype_and_perf()
