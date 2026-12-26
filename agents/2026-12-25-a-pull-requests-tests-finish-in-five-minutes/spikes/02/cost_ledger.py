"""Charge every worker's time to the machinery that spent it: engines, connections, statements, compiling, DDL, GC.

A pytest plugin, loaded with ``-p cost_ledger`` beside ``-p phase_recorder``. ``COST_LEDGER_DIR`` names the folder
that takes one JSON file for each worker. Each bucket holds how many times it was entered, and its wall and
processor seconds on the thread that entered it. The buckets overlap on purpose (a first touch holds its DDL, which
holds its compiling); ``ledger.py`` says which lies in which. Nothing under ``tests/`` changes.
"""

from __future__ import annotations

import gc
import json
import os
import threading
import time
from collections import defaultdict
from functools import wraps
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event
from sqlalchemy.ext.asyncio import engine as async_engine
from sqlalchemy.pool import base as pool_base
from sqlalchemy.sql import compiler
from sqlalchemy.sql.schema import MetaData

from vfs.base import AsyncVirtualFileSystem
from vfs.kernel_store.store import KernelStore
from vfs.models import rows
from vfs.storage.backends.database import engine as host_module

_LEDGER: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0.0])
_DEPTH = threading.local()
_BY_TEST: dict[str, dict[str, float]] = {}
_NOW: list[str] = ["(outside)"]


def _charge(name: str, wall: float, processor: float) -> None:
    held = _LEDGER[name]
    held[0] += 1
    held[1] += wall
    held[2] += processor


def _timed(name: str, function: Any) -> Any:
    """*function* charged to *name*, its outermost call alone."""

    @wraps(function)
    def inner(*args: Any, **kwargs: Any) -> Any:
        depths = _DEPTH.__dict__
        if depths.get(name):
            return function(*args, **kwargs)
        depths[name] = True
        wall, processor = time.perf_counter(), time.thread_time()
        try:
            return function(*args, **kwargs)
        finally:
            depths[name] = False
            _charge(name, time.perf_counter() - wall, time.thread_time() - processor)

    return inner


def _timed_async(name: str, function: Any) -> Any:
    @wraps(function)
    async def inner(*args: Any, **kwargs: Any) -> Any:
        wall, processor = time.perf_counter(), time.thread_time()
        try:
            return await function(*args, **kwargs)
        finally:
            _charge(name, time.perf_counter() - wall, time.thread_time() - processor)

    return inner


def _patch() -> None:
    pool_base._ConnectionRecord._ConnectionRecord__connect = _timed(  # type: ignore[attr-defined]
        "connection opened", pool_base._ConnectionRecord._ConnectionRecord__connect  # type: ignore[attr-defined]
    )
    compiler.SQLCompiler.__init__ = _timed("statement compiled", compiler.SQLCompiler.__init__)  # type: ignore[method-assign]
    compiler.DDLCompiler.__init__ = _timed("ddl compiled", compiler.DDLCompiler.__init__)  # type: ignore[method-assign]
    MetaData.create_all = _timed("create_all", MetaData.create_all)  # type: ignore[method-assign]
    host_module.EngineHost.ensure_ready = _first_touch(host_module.EngineHost.ensure_ready)  # type: ignore[method-assign]
    host_module.EngineHost.__init__ = _timed("host built", host_module.EngineHost.__init__)  # type: ignore[method-assign]
    host_module.EngineHost.close = _timed_async("host closed", host_module.EngineHost.close)  # type: ignore[method-assign]
    KernelStore.__init__ = _timed("kernel store built", KernelStore.__init__)  # type: ignore[method-assign]
    AsyncVirtualFileSystem.__init__ = _timed("file system built", AsyncVirtualFileSystem.__init__)  # type: ignore[method-assign]
    host_module.build_vfs_tables = _timed("vfs tables built", rows.build_vfs_tables)
    async_engine._create_engine = _timed("engine made", async_engine._create_engine)  # type: ignore[attr-defined]


def _first_touch(function: Any) -> Any:
    @wraps(function)
    async def inner(self: Any) -> Any:
        if self._ready:
            return await function(self)
        wall, processor = time.perf_counter(), time.thread_time()
        try:
            return await function(self)
        finally:
            _charge("first touch", time.perf_counter() - wall, time.thread_time() - processor)

    return inner


def _kind(statement: str) -> str:
    word = statement.lstrip().split(None, 2)[:2]
    head = word[0].upper() if word else "?"
    if head in ("CREATE", "DROP", "ALTER") and len(word) > 1:
        return f"{head} {word[1].upper()}"
    return head


@event.listens_for(Engine, "before_cursor_execute")
def _before(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
    conn.info["cost_ledger"] = (time.perf_counter(), time.thread_time())


@event.listens_for(Engine, "after_cursor_execute")
def _after(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
    wall, processor = conn.info.pop("cost_ledger", (time.perf_counter(), time.thread_time()))
    spent = time.perf_counter() - wall
    name = f"{conn.dialect.name} {_kind(statement)}"
    _charge(f"sent: {name}", spent, time.thread_time() - processor)
    _charge("statement sent", spent, time.thread_time() - processor)
    test = _BY_TEST.setdefault(_NOW[0], defaultdict(float))
    test["statements"] += 1
    test["statement_s"] += spent


for _event in ("commit", "rollback"):
    event.listen(Engine, _event, lambda conn, _name=_event: _charge(f"{conn.dialect.name} {_name}", 0.0, 0.0))

_GC: list[tuple[float, float]] = []


def _collected(phase: str, info: dict[str, int]) -> None:
    if phase == "start":
        _GC.append((time.perf_counter(), time.thread_time()))
    elif _GC:
        wall, processor = _GC.pop()
        _charge(f"gc generation {info['generation']}", time.perf_counter() - wall, time.thread_time() - processor)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Any:
    _NOW[0] = item.nodeid
    wall, processor = time.perf_counter(), time.process_time()
    try:
        return (yield)
    finally:
        _charge("test protocol", time.perf_counter() - wall, time.process_time() - processor)
        _NOW[0] = "(outside)"


def pytest_configure(config: pytest.Config) -> None:
    if os.environ.get("COST_LEDGER_DIR"):
        _patch()
        gc.callbacks.append(_collected)


def pytest_unconfigure(config: pytest.Config) -> None:
    if folder := os.environ.get("COST_LEDGER_DIR"):
        gc.callbacks.remove(_collected)
        worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
        Path(folder).mkdir(parents=True, exist_ok=True)
        spent = os.times()
        whole = {"own": time.process_time(), "children": spent.children_user + spent.children_system}
        text = json.dumps({"whole": whole, "ledger": _LEDGER, "tests": _BY_TEST})
        (Path(folder) / f"{worker}.json").write_text(text)
