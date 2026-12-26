"""Keep only the tests whose id is a line of the file ``KEEP_IDS`` names; loaded with ``-p keep_ids``."""
import os
from pathlib import Path
import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    wanted = frozenset(Path(os.environ["KEEP_IDS"]).read_text().splitlines())
    dropped = [item for item in items if item.nodeid not in wanted]
    config.hook.pytest_deselected(items=dropped)
    items[:] = [item for item in items if item.nodeid in wanted]
