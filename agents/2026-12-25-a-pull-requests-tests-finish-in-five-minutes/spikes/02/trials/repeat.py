"""Run each selected test ``REPEAT`` times: ``-p repeat``."""

import os

import pytest


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    metafunc.fixturenames.append("_again")
    metafunc.parametrize("_again", range(int(os.environ.get("REPEAT", "1"))))
