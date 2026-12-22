"""The double of a program's run, for the tests that ask what a word is handed and what its end answers."""

from __future__ import annotations

import pytest

from tests.support.programs import ProgramDouble
from vfs import base as base_module
from vfs.programs import words as words_module


@pytest.fixture
def double(monkeypatch: pytest.MonkeyPatch) -> ProgramDouble:
    """What stands for wasiverse's runs, with every program downloaded; the manuals are still wasiverse's own."""
    made = ProgramDouble()
    monkeypatch.setattr(words_module, "shared_wasiverse", lambda: made)
    monkeypatch.setattr(base_module, "downloaded_programs", lambda: made.downloaded)
    return made
