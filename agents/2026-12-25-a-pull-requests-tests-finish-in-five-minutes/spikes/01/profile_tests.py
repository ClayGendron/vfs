"""Profile the selected tests' set-up and call together and print the costliest functions.

A pytest plugin, loaded with ``-p profile_tests -n 0``. ``PROFILE_EVERY=20`` keeps one test in twenty,
which samples the whole suite; the threads a driver starts are not in the profile.
"""

from __future__ import annotations

import cProfile
import io
import os
import pstats
from typing import Any

import pytest

_PROFILE = cProfile.Profile()


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    items[:] = items[:: int(os.environ.get("PROFILE_EVERY", "1"))]


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Any:
    _PROFILE.enable()
    try:
        return (yield)
    finally:
        _PROFILE.disable()


def pytest_terminal_summary(terminalreporter: Any) -> None:
    for order in ("cumulative", "tottime"):
        text = io.StringIO()
        pstats.Stats(_PROFILE, stream=text).sort_stats(order).print_stats(int(os.environ.get("PROFILE_ROWS", "45")))
        terminalreporter.write_line(text.getvalue())
