"""Keep one collected test in ``EVERY_NTH``, so one slice stands for the suite in a comparison of two settings.

A pytest plugin, loaded with ``-p every_nth``. The same tests are kept each time the tree is the same.
"""

from __future__ import annotations

import os

import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    items[:] = items[:: int(os.environ.get("EVERY_NTH", "1"))]
