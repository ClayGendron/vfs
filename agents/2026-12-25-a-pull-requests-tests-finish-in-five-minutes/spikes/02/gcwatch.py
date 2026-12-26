"""Write each worker's collector time by generation, its peak memory and its live objects at the end.

``-p gcwatch`` with ``GCWATCH_DIR`` set; one line a process in ``gcwatch.txt``.
"""

from __future__ import annotations

import gc
import os
import resource
import time
from typing import Any

_SPENT = [0.0, 0.0, 0.0]
_PASSES = [0, 0, 0]
_BEGAN = [0.0]


def _watch(phase: str, info: dict[str, Any]) -> None:
    if phase == "start":
        _BEGAN[0] = time.perf_counter()
        return
    _SPENT[info["generation"]] += time.perf_counter() - _BEGAN[0]
    _PASSES[info["generation"]] += 1


def pytest_configure() -> None:
    gc.callbacks.append(_watch)


def pytest_unconfigure() -> None:
    gc.callbacks.remove(_watch)
    spent = " ".join(f"gen{at}: {_PASSES[at]} passes {_SPENT[at]:.1f} s;" for at in range(3))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
    with open(os.path.join(os.environ["GCWATCH_DIR"], "gcwatch.txt"), "a") as out:
        out.write(f"{worker} {spent} peak {peak} MB; live {len(gc.get_objects())}, set aside {gc.get_freeze_count()}\n")
