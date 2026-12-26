"""Deselect every collected test whose id is a line of the file ``DROP_IDS`` names; loaded with ``-p drop_ids``."""
from __future__ import annotations
import os
from pathlib import Path
import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    gone = frozenset(line for line in Path(os.environ["DROP_IDS"]).read_text().splitlines() if "::" in line)
    dropped = [item for item in items if item.nodeid in gone]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = [item for item in items if item.nodeid not in gone]
