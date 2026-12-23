"""The harness that runs the documentation's examples closes what a page opened.

The harness is the repository's root ``conftest.py``; it is loaded here by path, since
``import conftest`` names whichever conftest pytest imported first.
"""

from __future__ import annotations

import importlib.util
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType

    from sybil import Document

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def _harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location("vfs_doc_examples_harness", ROOT_CONFTEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _page(harness: ModuleType, tmp_path: Path, *fences: str) -> Document:
    page = tmp_path / "page.md"
    page.write_text("\n".join(f"```python\n{fence}```\n" for fence in fences))
    return harness.SYBIL.parse(page)


def _run_page(harness: ModuleType, document: Document) -> None:
    harness.SYBIL.setup(document.namespace)
    try:
        for example in document:
            example.evaluate()
    finally:
        harness.SYBIL.teardown(document.namespace)


def test_a_page_that_binds_fs_again_leaves_no_thread_running(tmp_path: Path) -> None:
    harness = _harness()
    document = _page(
        harness,
        tmp_path,
        "from vfs import AsyncVirtualFileSystem\n\n"
        'await fs.write(path="/a.md", content="first")\n'
        "other = AsyncVirtualFileSystem(storage=storage)\n"
        'await other.write(path="/b.md", content="second")\n',
        'fs = other = AsyncVirtualFileSystem(storage=storage)\nawait fs.write(path="/c.md", content="third")\n',
    )
    before = set(threading.enumerate())

    _run_page(harness, document)

    pools = harness.PROCESS_POOL_PREFIXES
    left = [t.name for t in threading.enumerate() if t not in before and not t.name.startswith(pools)]
    assert left == []


def test_a_sync_face_whose_name_is_bound_again_is_closed(tmp_path: Path) -> None:
    harness = _harness()
    document = _page(
        harness,
        tmp_path,
        "from vfs import InMemoryStorage, VirtualFileSystem\n\n"
        "face = VirtualFileSystem(storage=InMemoryStorage())\n"
        "faces = [face]\n",
        "face = VirtualFileSystem(storage=InMemoryStorage())\nfaces.append(face)\n",
    )
    try:
        _run_page(harness, document)
        assert [face.closed for face in document.namespace["faces"]] == [True, True]
    finally:
        for face in document.namespace["faces"]:
            face.close()


def test_a_face_bound_by_an_example_that_fails_is_closed(tmp_path: Path) -> None:
    harness = _harness()
    document = _page(
        harness,
        tmp_path,
        "from vfs import InMemoryStorage, VirtualFileSystem\n\n"
        "face = VirtualFileSystem(storage=InMemoryStorage())\n"
        "faces = [face]\n"
        'raise LookupError("the example failed")\n',
        "face = None\n",
    )
    failing, rebinding = document
    came_from = Path.cwd()
    harness.SYBIL.setup(document.namespace)
    try:
        with pytest.raises(LookupError, match="the example failed"):
            failing.evaluate()
        rebinding.evaluate()
        harness.SYBIL.teardown(document.namespace)
        assert [face.closed for face in document.namespace["faces"]] == [True]
    finally:
        os.chdir(came_from)
        for face in document.namespace["faces"]:
            face.close()


def test_the_teardown_refuses_a_thread_the_page_left_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    harness = _harness()
    monkeypatch.setattr(harness, "THREAD_DEADLINE_SECONDS", 0.0)
    document = _page(harness, tmp_path, "straggler.start()\n")
    release = threading.Event()
    straggler = threading.Thread(target=release.wait, name="straggler")
    document.namespace["straggler"] = straggler
    try:
        with pytest.raises(AssertionError, match="straggler"):
            _run_page(harness, document)
    finally:
        release.set()
        straggler.join()


def test_a_close_that_fails_stops_no_other_step_of_the_teardown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = _harness()
    monkeypatch.setattr(harness, "THREAD_DEADLINE_SECONDS", 0.0)
    document = _page(
        harness,
        tmp_path,
        "import asyncio\n"
        "from pathlib import Path\n\n"
        "from vfs import AsyncVirtualFileSystem, InMemoryStorage, VirtualFileSystem\n\n"
        "class Refuses(AsyncVirtualFileSystem):\n"
        "    async def close(self):\n"
        "        await super().close()\n"
        '        raise RuntimeError("the close failed")\n\n'
        "await asyncio.sleep(0)\n"
        "loop = asyncio.get_running_loop()\n"
        "scratch = Path.cwd()\n"
        "refuses = Refuses(storage=InMemoryStorage())\n"
        "later = AsyncVirtualFileSystem(storage=InMemoryStorage())\n"
        "face = VirtualFileSystem(storage=InMemoryStorage())\n"
        "straggler.start()\n",
    )
    release = threading.Event()
    straggler = threading.Thread(target=release.wait, name="straggler")
    document.namespace["straggler"] = straggler
    came_from = Path.cwd()
    try:
        with pytest.raises(ExceptionGroup) as failure:
            _run_page(harness, document)
        page = document.namespace
        closed = (page["later"].mounts(), page["face"].closed, page["loop"].is_closed())
    finally:
        release.set()
        straggler.join()
        document.namespace["face"].close()
    assert closed == ((), True, True)
    assert failure.group_contains(RuntimeError, match="the close failed")
    assert failure.group_contains(AssertionError, match="straggler")
    assert Path.cwd() == came_from
    assert not page["scratch"].exists()
