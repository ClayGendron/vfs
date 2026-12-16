"""The complexity ledger: every hand-kept line still says what it is listed for, and the diff counts add up."""

from __future__ import annotations

import pytest

from ..ledger import HEADS, ITEMS, Item, diff_counts, line_at


@pytest.mark.parametrize("item", ITEMS, ids=lambda item: f"{item.head[:8]}:{item.path}:{item.line}")
def test_each_listed_line_still_holds_its_item(item: Item) -> None:
    assert item.needle in line_at(item.head, item.path, item.line)


def test_every_item_belongs_to_a_head_of_the_ledger() -> None:
    assert {item.head for item in ITEMS} <= set(HEADS)


def test_the_materialization_head_adds_four_tables() -> None:
    counts = diff_counts(HEADS[1], HEADS[2])
    assert counts["tables"] == 4
    assert counts["src_added"] > counts["src_removed"] > 0
