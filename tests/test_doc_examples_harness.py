"""The harness that runs the documentation's examples closes what a page opened.

The harness is the repository's root ``conftest.py``; it is loaded here by path, since
``import conftest`` names whichever conftest pytest imported first.
"""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def _harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location("vfs_doc_examples_harness", ROOT_CONFTEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_page(harness: ModuleType, page: Path) -> None:
    document = harness.SYBIL.parse(page)
    harness.SYBIL.setup(document.namespace)
    try:
        for example in document:
            example.evaluate()
    finally:
        harness.SYBIL.teardown(document.namespace)


def test_a_page_that_binds_fs_again_leaves_no_thread_running(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(
        "```python\n"
        "from vfs import AsyncVirtualFileSystem\n\n"
        'await fs.write(path="/a.md", content="first")\n'
        "other = AsyncVirtualFileSystem(storage=storage)\n"
        'await other.write(path="/b.md", content="second")\n'
        "```\n\n"
        "```python\n"
        "fs = other = AsyncVirtualFileSystem(storage=storage)\n"
        'await fs.write(path="/c.md", content="third")\n'
        "```\n"
    )
    harness = _harness()
    before = set(threading.enumerate())

    _run_page(harness, page)

    pools = harness.PROCESS_POOL_PREFIXES
    left = [t.name for t in threading.enumerate() if t not in before and not t.name.startswith(pools)]
    assert left == []


def test_the_teardown_refuses_a_thread_the_page_left_running() -> None:
    harness = _harness()
    started = harness.page_threads()
    release = threading.Event()
    straggler = threading.Thread(target=release.wait, name="straggler")
    straggler.start()
    try:
        with pytest.raises(AssertionError, match="straggler"):
            harness.assert_page_threads_ended(started, deadline=0.0)
    finally:
        release.set()
        straggler.join()
    harness.assert_page_threads_ended(started, deadline=0.0)
