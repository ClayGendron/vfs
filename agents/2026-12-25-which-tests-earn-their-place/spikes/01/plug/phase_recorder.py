"""Record what each test's set-up, call and teardown cost, one tab-separated file for each worker.

A pytest plugin, loaded with ``-p phase_recorder`` and this folder on ``PYTHONPATH``. A row is the kind
(``phase``, ``fixture``, ``session``), the name, the phase, the start, and the wall, own-process and
child-process seconds. Wall time far above the processor seconds is a wait. Nothing under ``tests/`` changes.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import pytest

_BORN = time.time()


def _now() -> tuple[float, float, float]:
    spent = os.times()
    return time.perf_counter(), time.process_time(), spent.children_user + spent.children_system


class Recorder:
    """The rows of one process, written as the session ends."""

    def __init__(self, folder: Path, worker: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.file = (folder / f"{worker}.tsv").open("w", buffering=1 << 16)

    def row(self, kind: str, name: str, phase: str, before: tuple[float, float, float]) -> None:
        after = _now()
        wall, own, children = (b - a for a, b in zip(before, after, strict=True))
        self.file.write(f"{kind}\t{name}\t{phase}\t{time.time() - wall:.3f}\t{wall:.6f}\t{own:.6f}\t{children:.6f}\n")

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Any:
        before = _now()
        try:
            return (yield)
        finally:
            self.row("phase", item.nodeid, "setup", before)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Any:
        before = _now()
        try:
            return (yield)
        finally:
            self.row("phase", item.nodeid, "call", before)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_teardown(self, item: pytest.Item) -> Any:
        before = _now()
        try:
            return (yield)
        finally:
            self.row("phase", item.nodeid, "teardown", before)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_fixture_setup(self, fixturedef: Any, request: Any) -> Any:
        before = _now()
        try:
            return (yield)
        finally:
            self.row("fixture", f"{fixturedef.baseid}::{fixturedef.argname}", fixturedef.scope, before)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection(self, session: pytest.Session) -> Any:
        self.file.write(
            f"session\tborn\timport\t{_BORN:.3f}\t{time.time() - _BORN:.6f}\t{time.process_time():.6f}\t0\n"
        )
        before = _now()
        try:
            return (yield)
        finally:
            self.row("session", "collection", "collect", before)

    def pytest_unconfigure(self) -> None:
        self.file.write(f"session\tend\tend\t{time.time():.3f}\t0\t{time.process_time():.6f}\t0\n")
        self.file.close()


def pytest_configure(config: pytest.Config) -> None:
    folder = os.environ.get("PHASE_RECORDER_DIR")
    if folder:
        worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
        config.pluginmanager.register(Recorder(Path(folder), worker), "phase-recorder-rows")
