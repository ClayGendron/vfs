"""Probe 3: Edge cases, first-fit inbound base64 spy counts, legacy row data + block interaction, and 10k scale."""

from __future__ import annotations

import base64
import time
from typing import Any
from unittest.mock import patch

import mcp_types

from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, Outcome, Rows, Run, Severity

# Import prototype from probe 2
import importlib.util
from pathlib import Path as FsPath

import sys

_PROTO_PATH = FsPath(__file__).resolve().parent / "prototype_inverse.py"
_spec = importlib.util.spec_from_file_location("prototype_inverse", _PROTO_PATH)
assert _spec is not None and _spec.loader is not None
proto = importlib.util.module_from_spec(_spec)
sys.modules["prototype_inverse"] = proto
_spec.loader.exec_module(proto)


def main() -> None:
    M = 1 << 20

    print("=== 1. Inbound first-fit media budgets + zero decode on oversized blocks (spy count) ===")
    raw_sizes = [M + 1, M, M, M, M - 3, 4, 3]
    rows = [
        EntryRow(
            path=Path(f"/img/{i}.png"),
            kind="file",
            source="bytes",
            mime_type="image/png",
            size_bytes=sz,
            version=1,
        )
        for i, sz in enumerate(raw_sizes)
    ]
    payload = Rows[EntryRow](ops=("read",), rows=rows).to_payload()
    blocks: list[dict[str, Any]] = [{"type": "text", "text": "listing"}]
    for i, sz in enumerate(raw_sizes):
        b64 = base64.b64encode(bytes([i & 0xFF]) * sz).decode("ascii")
        blocks.append(
            {
                "type": "image",
                "data": b64,
                "mimeType": "image/png",
                "_meta": {"dev.vfs/path": f"/img/{i}.png", "dev.vfs/version": 1},
            }
        )

    decode_calls = 0
    real_b64decode = base64.b64decode

    def spy_decode(*args: Any, **kwargs: Any) -> bytes:
        nonlocal decode_calls
        decode_calls += 1
        return real_b64decode(*args, **kwargs)

    with patch.object(base64, "b64decode", side_effect=spy_decode):
        res = proto.from_call_tool_result(
            {"isError": False, "structuredContent": payload, "content": blocks},
            at="/tmp/ff",
        )
    assert isinstance(res, Rows)
    admitted = [i for i, r in enumerate(res.rows) if r.data is not None]
    total_raw = sum(len(r.data) for r in res.rows if r.data is not None)
    print(f"  sizes={raw_sizes}")
    print(f"  admitted indices={admitted}, total_raw={total_raw} (expected {4 * M}), b64decode calls={decode_calls}")
    assert admitted == [1, 2, 3, 4, 6]
    assert total_raw == 4 * M
    assert decode_calls == 5  # ZERO decode calls on index 0 (M+1) and index 5 (would exceed 4 MiB)!
    assert len(res.errors) == 2 and all(e.kind is ErrorKind.truncated for e in res.errors)

    print("\n=== 2. Legacy embedded row['data'] + matching & disagreeing ImageContent ===")
    # Row 0: legacy urlsafe data + matching ImageContent -> kept once, 0 warnings, charged once
    # Row 1: legacy urlsafe data + disagreeing ImageContent -> existing data kept, 1 warning
    # Row 2: oversized legacy row['data'] -> stripped before EntryRow decode, 1 truncated warning, metadata kept
    legacy_payload = {
        "success": True,
        "ops": ["read"],
        "rows": [
            {"path": "/a.png", "kind": "file", "source": "bytes", "mime_type": "image/png", "data": "-_8="},
            {"path": "/b.png", "kind": "file", "source": "bytes", "mime_type": "image/png", "data": "-_8="},
            {"path": "/big.png", "kind": "file", "source": "bytes", "mime_type": "image/png", "data": "A" * (2 * M)},
        ],
        "errors": [],
    }
    legacy_blocks = [
        {"type": "image", "data": "+/8=", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/a.png"}},
        {"type": "image", "data": "AAAA", "mimeType": "image/png", "_meta": {"dev.vfs/path": "/b.png"}},
    ]
    decode_calls = 0
    with patch.object(base64, "b64decode", side_effect=spy_decode):
        leg = proto.from_call_tool_result(
            {"isError": False, "structuredContent": legacy_payload, "content": legacy_blocks},
            at="/tmp/leg",
        )
    assert isinstance(leg, Rows)
    assert leg.rows[0].data == b"\xfb\xff"
    assert leg.rows[1].data == b"\xfb\xff"  # existing body preserved!
    assert leg.rows[2].data is None and "data" not in leg.rows[2].populated
    assert len(leg.errors) == 2  # 1 truncated (row 2) + 1 disagreeing (block 1)
    assert leg.errors[0].kind is ErrorKind.truncated
    assert leg.errors[1].kind is ErrorKind.internal
    print(f"  legacy + blocks: rows=[len={len(leg.rows[0].data or b'')}, len={len(leg.rows[1].data or b'')}, None], errors={[(str(e.kind), e.message) for e in leg.errors]}, b64decode calls={decode_calls}")

    print("\n=== 3. 10,000-row native payload round-trip ===")
    rows_10k = [EntryRow(path=Path(f"/batch/f{i:05d}.txt"), kind="file", size_bytes=100) for i in range(10_000)]
    payload_10k = Rows[EntryRow](ops=("ls",), rows=rows_10k).to_payload()
    t0 = time.perf_counter()
    back_10k = proto.from_call_tool_result(
        {"isError": False, "structuredContent": payload_10k, "content": [{"type": "text", "text": "..."}]},
        at="/tmp/10k",
    )
    dt_ms = (time.perf_counter() - t0) * 1000
    assert isinstance(back_10k, Rows) and len(back_10k.rows) == 10_000
    print(f"  10,000-row native decode (note: prototype validates rows twice; real impl uses _from_payload_indexed once): {dt_ms:.1f} ms")

    print("\n=== 4. 10,000-block foreign reply capped cleanly by budgets.payload_bytes ===")
    blocks_10k = [{"type": "text", "text": "x" * 1000} for _ in range(10_000)]
    tight_budgets = proto.WireBudgets(payload_bytes=32_768)
    t0 = time.perf_counter()
    f_res = proto.from_call_tool_result(
        {"isError": False, "content": blocks_10k},
        at="/tmp/foreign10k",
        budgets=tight_budgets,
    )
    dt_ms = (time.perf_counter() - t0) * 1000
    assert isinstance(f_res, Rows)
    elided = f_res.errors[-1].data["vfs.elided"]["blocks"]
    print(f"  10,000 x 1KB foreign blocks under payload_bytes=32768 -> kept={len(f_res.rows)}, omitted={elided}, sum={len(f_res.rows) + elided}, time={dt_ms:.2f} ms")
    assert len(f_res.rows) + elided == 10_000

    print("\n=== 5. Zero media budgets disable all inbound media (incl. 0-byte images) ===")
    zero_b = proto.WireBudgets(media_blocks=0)
    z_res = proto.from_call_tool_result(
        {"isError": False, "content": [{"type": "image", "data": "", "mimeType": "image/png"}]},
        at="/tmp/zero",
        budgets=zero_b,
    )
    assert isinstance(z_res, Rows)
    assert z_res.rows[0].data is None and "data" not in z_res.rows[0].populated
    assert z_res.errors[0].kind is ErrorKind.truncated
    print("  media_blocks=0 rejects 0-byte image -> metadata-only row + truncated warning: PASS")

    print("\n=== 6. Foreign reply with empty content and no structuredContent ===")
    empty_res = proto.from_call_tool_result({"isError": False, "content": []}, at="/tmp/empty")
    assert isinstance(empty_res, Rows) and empty_res.success and len(empty_res.rows) == 0 and not empty_res.errors
    print("  empty foreign reply -> empty Rows[EntryRow] with success=True: PASS")

    print("\n=== 7. Native reply with answer=override for forward-compatible unknown op ===")
    fwd = proto.from_call_tool_result(
        {"isError": False, "structuredContent": {"success": True, "ops": ["versions"], "rows": [{"path": "/a.txt", "version": 2}], "errors": []}, "content": []},
        at="/tmp/fwd",
    )
    assert isinstance(fwd, Rows) and len(fwd.rows) == 1 and fwd.rows[0].version == 2
    print("  forward-compatible unknown op ['versions'] with rows -> Rows[EntryRow]: PASS")


if __name__ == "__main__":
    main()
