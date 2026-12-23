"""The documentation's code examples are tests.

Every ``python`` fence in ``README.md`` and under the four Diátaxis
directories runs against the live package through Sybil, one namespace
per page, in document order. A page gets a fresh SQLite-backed
``storage`` and ``fs`` before its first example. After its last, every
kernel and sync face the page bound to a name is closed, even one whose
name a later example bound again or whose example failed, and no thread
the page started may still be running. A close that fails stops no other
step, and what failed is raised once every step has run. The page runs
inside a scratch directory so a relative database path in an example
lands there, not in the repo. Top-level ``await`` is allowed in a fence.

    uv run pytest docs README.md

A fence that is not runnable (a signature, a sketch) is preceded by
``<!-- skip: next -->`` in the Markdown.
"""

from __future__ import annotations

import ast
import asyncio
import os
import shutil
import tempfile
import threading
import time
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sybil import Sybil
from sybil.evaluators.python import pad
from sybil.parsers.markdown import CodeBlockParser, SkipParser

from vfs import AsyncVirtualFileSystem, VirtualFileSystem
from vfs.exceptions import raise_lone_or_group
from vfs.storage.backends.database import DatabaseStorage

if TYPE_CHECKING:
    from collections.abc import Callable

    from sybil import Example

DOC_PATTERNS = (
    "README.md",
    "docs/tutorials/*.md",
    "docs/how-to/*.md",
    "docs/reference/*.md",
    "docs/explanation/*.md",
)

_LOOP = "__loop__"
_TMP = "__tmp__"
_CWD = "__cwd__"
_OPENED = "__opened__"
_THREADS = "__threads__"

# The process-wide pools of vfs.offload, started on first use and kept for the life of the process.
PROCESS_POOL_PREFIXES = ("vfs-offload", "vfs-shell")
THREAD_DEADLINE_SECONDS = 10.0


class AsyncPythonEvaluator:
    """Run a fence in the page namespace, awaiting it when it awaits."""

    def __call__(self, example: Example) -> None:
        __tracebackhide__ = True
        source = pad(example.parsed, example.line + example.parsed.line_offset)
        code = compile(source, example.path, "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT, dont_inherit=True)
        try:
            outcome = eval(code, example.namespace)
            if asyncio.iscoroutine(outcome):
                example.namespace[_LOOP].run_until_complete(outcome)
        finally:
            example.namespace.pop("__builtins__", None)
            _remember_opened(example.namespace)


# ---------------------------------------------------------------------------
# Threads a page leaves behind
# ---------------------------------------------------------------------------


def page_threads() -> set[threading.Thread]:
    """The threads alive now, taken before a page's first example."""
    return set(threading.enumerate())


def assert_page_threads_ended(started: set[threading.Thread]) -> None:
    """Refuse a thread the page started that is still running after ``THREAD_DEADLINE_SECONDS``."""
    left = [t for t in threading.enumerate() if t not in started and not t.name.startswith(PROCESS_POOL_PREFIXES)]
    end = time.monotonic() + THREAD_DEADLINE_SECONDS
    for thread in left:
        thread.join(timeout=max(0.0, end - time.monotonic()))
    running = [t.name for t in left if t.is_alive()]
    assert not running, f"threads the page started are still running after its teardown: {running}"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _setup(namespace: dict[str, Any]) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="vfs-docs-"))
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp}/vfs.sqlite")
    namespace[_TMP] = tmp
    namespace[_THREADS] = page_threads()
    namespace[_CWD] = Path.cwd()
    namespace[_LOOP] = asyncio.new_event_loop()
    namespace["storage"] = storage
    namespace["fs"] = AsyncVirtualFileSystem(storage=storage)
    namespace[_OPENED] = {}
    _remember_opened(namespace)
    os.chdir(tmp)


def _teardown(namespace: dict[str, Any]) -> None:
    loop: asyncio.AbstractEventLoop = namespace[_LOOP]
    _remember_opened(namespace)
    opened = namespace[_OPENED].values()
    steps: list[Callable[[], None]] = [
        *(partial(_close_kernel, loop, v) for v in opened if isinstance(v, AsyncVirtualFileSystem)),
        *(v.close for v in opened if isinstance(v, VirtualFileSystem)),
        loop.close,
        partial(assert_page_threads_ended, namespace[_THREADS]),
    ]
    failures: list[Exception] = []
    try:
        for step in steps:
            try:
                step()
            except Exception as failure:
                failures.append(failure)
    finally:
        os.chdir(namespace[_CWD])
        shutil.rmtree(namespace[_TMP], ignore_errors=True)
    raise_lone_or_group(failures, "errors while closing the page")


def _close_kernel(loop: asyncio.AbstractEventLoop, kernel: AsyncVirtualFileSystem) -> None:
    loop.run_until_complete(kernel.close())


def _remember_opened(namespace: dict[str, Any]) -> None:
    """Keep every kernel and sync face bound in the page, so binding a name again does not lose one."""
    opened: dict[int, Any] = namespace[_OPENED]
    for value in namespace.values():
        if isinstance(value, (AsyncVirtualFileSystem, VirtualFileSystem)):
            opened.setdefault(id(value), value)


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

SYBIL = Sybil(
    parsers=[CodeBlockParser(language="python", evaluator=AsyncPythonEvaluator()), SkipParser()],
    patterns=DOC_PATTERNS,
    setup=_setup,
    teardown=_teardown,
)
pytest_collect_file = SYBIL.pytest()
