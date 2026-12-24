"""The double of a program's run, and the one image of Python that the tests of a real one start from.

The double is for the tests that ask what a word is handed and what its end answers. The image takes about ten
seconds and 600 MiB to make, so one worker of a run makes it and every other loads the file it saved.
"""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

import pytest

from tests.support.programs import ProgramDouble
from vfs import base as base_module
from vfs.programs import image as image_module
from vfs.programs import words as words_module

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path as FsPath


@pytest.fixture
def double(monkeypatch: pytest.MonkeyPatch) -> ProgramDouble:
    """What stands for wasiverse's runs, with every program downloaded; the manuals are still wasiverse's own.

    It stands for the image of Python too, of which the process holds none as the test begins.
    """
    made = ProgramDouble()
    monkeypatch.setattr(image_module, "shared_wasiverse", lambda: made)
    monkeypatch.setattr(image_module, "Snapshot", made)
    monkeypatch.setattr(image_module, "_images", {})
    monkeypatch.setattr(words_module, "shared_wasiverse", lambda: made)
    monkeypatch.setattr(base_module, "downloaded_programs", lambda: made.downloaded)
    return made


@pytest.fixture(scope="session")
def _saved_image(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The file of the run's one image, made by the first worker that asks and waited for by each other one."""
    base: FsPath = tmp_path_factory.getbasetemp()
    shared = base.parent if "PYTEST_XDIST_WORKER" in os.environ else base
    image, claim, failed = (shared / f"python-image{end}" for end in ("", ".claim", ".failed"))
    try:
        claim.touch(exist_ok=False)
    except FileExistsError:
        while not image.exists():
            if failed.exists():
                pytest.fail(f"another worker could not make the image of Python: {failed.read_text()}")
            time.sleep(0.05)
        return str(image)
    try:
        image_module.save_python_image(str(image))
    except Exception as exc:
        failed.write_text(str(exc))
        raise
    return str(image)


@pytest.fixture(scope="module")
def python_image(_saved_image: str) -> Iterator[str]:
    """The saved image's path. The memory this process holds of it is let go as the module's tests end."""
    yield _saved_image
    image_module._images.clear()
