"""The workloads as data: the default-call front calls ``traverse`` as an agent does when it names nothing."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from vfs import Authority, Principal

from .. import shapes
from ..workloads import FRONTS, authority


class _Recorder:
    """A storage that records the keyword arguments of each ``traverse`` call."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def traverse(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)


def _manifest() -> Any:
    seeds = {"gdrive_250": ["/users/u0002/own.c", "/shared/a.c", "/shared/b.c"]}
    return SimpleNamespace(traverse_seeds=seeds, shapes={"reader": shapes.READER})


def test_the_default_front_names_no_depth_and_no_limit() -> None:
    workloads = FRONTS["default"].workloads(_manifest())
    recorder = _Recorder()
    for workload in workloads:
        asyncio.run(workload.call(recorder))  # ty: ignore[invalid-argument-type]
    assert {frozenset(call) for call in recorder.calls} == {frozenset({"method", "path", "authority"})}


def test_the_default_front_walks_each_direction_from_a_leaf_a_star_and_the_hub() -> None:
    workloads = FRONTS["default"].workloads(_manifest())
    recorder = _Recorder()
    for workload in workloads:
        asyncio.run(workload.call(recorder))  # ty: ignore[invalid-argument-type]
    seen = {(call["method"], str(call["path"]), call["authority"]) for call in recorder.calls}
    nodes = (shapes.narrow_file(0), f"{shapes.GRAPH}/star.md", f"{shapes.GRAPH}/hub.md")
    for method in ("outbound", "inbound", "neighborhood"):
        for node in nodes:
            assert (method, node, authority("system")) in seen
        assert (method, f"{shapes.GRAPH}/hub.md", Authority.of(Principal(shapes.READER))) in seen
        assert (method, "/users/u0002/own.c", authority("gdrive_250")) in seen
    assert len({workload.name for workload in workloads}) == len(workloads) == 17


def test_the_default_front_walks_both_ways_from_a_neighbour_of_the_hub() -> None:
    workloads = FRONTS["default"].workloads(_manifest())
    recorder = _Recorder()
    for workload in workloads:
        asyncio.run(workload.call(recorder))  # ty: ignore[invalid-argument-type]
    seen = {(call["method"], str(call["path"]), call["authority"]) for call in recorder.calls}
    for who in (authority("system"), Authority.of(Principal(shapes.READER))):
        assert ("neighborhood", shapes.wide_file(0), who) in seen
    names = {workload.name for workload in workloads}
    assert {"default_neighborhood_hub_neighbour_system", "default_neighborhood_hub_neighbour_reader"} <= names
