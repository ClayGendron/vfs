"""The bounds of one MCP reply: what :class:`~vfs.mcp.budgets.WireBudgets` holds and what it refuses."""

from __future__ import annotations

from typing import Any

import pytest

from vfs.mcp.budgets import (
    DEFAULT_BUDGETS,
    MEDIA_BLOCK_BUDGET,
    MEDIA_BLOCK_BYTE_BUDGET,
    MEDIA_BYTE_BUDGET,
    MIN_PAYLOAD_BYTE_BUDGET,
    PAYLOAD_BYTE_BUDGET,
    PAYLOAD_ERROR_BUDGET,
    WireBudgets,
)
from vfs.results.cut import RENDER_CHARACTER_BUDGET


def test_wire_budgets_defaults_match_declared_constants() -> None:
    assert WireBudgets(RENDER_CHARACTER_BUDGET, PAYLOAD_BYTE_BUDGET, PAYLOAD_ERROR_BUDGET) == DEFAULT_BUDGETS
    full = WireBudgets(
        media_blocks=MEDIA_BLOCK_BUDGET,
        media_block_bytes=MEDIA_BLOCK_BYTE_BUDGET,
        media_bytes=MEDIA_BYTE_BUDGET,
    )
    assert full == DEFAULT_BUDGETS


def test_wire_budgets_accepts_zero_media_limits() -> None:
    zero = WireBudgets(media_blocks=0, media_block_bytes=0, media_bytes=0)
    assert (zero.media_blocks, zero.media_block_bytes, zero.media_bytes) == (0, 0, 0)


# One type check serves every field, so each field is refused once and each wrong type once.
@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        *((name, True) for name in ("text", "payload_bytes", "max_errors", "media_blocks", "media_block_bytes")),
        ("media_bytes", True),
        *(("text", value) for value in (False, None, 1.5, "100")),
    ],
)
def test_wire_budgets_rejects_non_integer_field(field: str, bad_value: Any) -> None:
    kwargs: dict[str, Any] = {field: bad_value}
    with pytest.raises(TypeError, match=field):
        WireBudgets(**kwargs)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("text", 0),
        ("text", -1),
        ("text", RENDER_CHARACTER_BUDGET + 1),
        ("payload_bytes", MIN_PAYLOAD_BYTE_BUDGET - 1),
        ("payload_bytes", PAYLOAD_BYTE_BUDGET + 1),
        ("max_errors", 0),
        ("max_errors", PAYLOAD_ERROR_BUDGET + 1),
        ("media_blocks", -1),
        ("media_blocks", MEDIA_BLOCK_BUDGET + 1),
        ("media_block_bytes", -1),
        ("media_block_bytes", MEDIA_BLOCK_BYTE_BUDGET + 1),
        ("media_bytes", -1),
        ("media_bytes", MEDIA_BYTE_BUDGET + 1),
    ],
)
def test_wire_budgets_rejects_out_of_range_field(field: str, bad_value: int) -> None:
    with pytest.raises(ValueError, match=field):
        WireBudgets(**{field: bad_value})
