"""What the eleven keyed verbs answer at the storage today, whether a JSON round trip keeps each answer whole, and how big a 10,000-entry answer is.

Run from a checkout that holds the same tree: ``uv run python <this file>``. It writes nothing outside memory.
The request-key code is not needed: every call here is keyless, at the storage seam and at the router.
"""

from __future__ import annotations

import asyncio
import json
import time
import zlib
from datetime import datetime
from typing import Any

from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import Result
from vfs.storage import ResolvedPair
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation

JSON_LEAVES = (str, int, float, bool, type(None))


def foreign_leaves(value: Any, where: str) -> list[str]:
    """Every leaf below *value* that JSON has no type for, by its place and its Python type."""
    if isinstance(value, dict):
        return [hit for key, item in value.items() for hit in foreign_leaves(item, f"{where}.{key}")]
    if isinstance(value, (list, tuple)):
        return [hit for index, item in enumerate(value) for hit in foreign_leaves(item, f"{where}[{index}]")]
    if isinstance(value, JSON_LEAVES):
        return []
    return [f"{where}: {type(value).__name__}"]


def report(name: str, result: Result) -> None:
    dumped = result.model_dump_json()
    back = Result.model_validate_json(dumped)
    leaves = foreign_leaves(result.model_extra or {}, "extra")
    for index, error in enumerate(result.errors):
        leaves += foreign_leaves(error.data or {}, f"errors[{index}].data")
    print(
        f"{name:28} success={result.success!s:5} rows={len(result.observations)} errors={len(result.errors)} "
        f"extras={sorted(result.model_extra or {})} json_bytes={len(dumped)} equal_after_round_trip={back == result} "
        f"same_json_twice={back.model_dump_json() == dumped} foreign_leaves={leaves}"
    )


async def storage_answers() -> None:
    print("== The eleven verbs at the storage seam, InMemoryStorage, the system caller")
    storage = InMemoryStorage()
    system = Authority.system()
    report("write create", await storage.write(entries=[Entry(path=Path("/a.txt"), content="one\n")], authority=system))
    report("write unchanged", await storage.write(entries=[Entry(path=Path("/a.txt"), content="one\n")], authority=system))
    report("write append", await storage.write(entries=[Entry(path=Path("/a.txt"), content="two\n")], append=True, authority=system))
    report("edit", await storage.edit(path=Path("/a.txt"), edits=[EditOperation("two", "three")], authority=system))
    report("mkdir", await storage.mkdir(path=Path("/d"), authority=system))
    report("mkdir exist_ok", await storage.mkdir(path=Path("/d"), exist_ok=True, authority=system))
    report("copy", await storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/d/b.txt"))], authority=system))
    report("move", await storage.move(operations=[ResolvedPair(Path("/d/b.txt"), Path("/d/c.txt"))], authority=system))
    edge = Edge(source=Path("/a.txt"), target=Path("/d/c.txt"), edge_type="cites")
    report("mkedge", await storage.mkedge(edges=[edge], authority=system))
    report("rmedge", await storage.rmedge(edges=[edge], authority=system))
    report("rmedge missing (warning)", await storage.rmedge(edges=[edge], authority=system))
    report("delete", await storage.delete(path=Path("/d/c.txt"), authority=system))
    report("restore", await storage.restore(path=Path("/d/c.txt"), authority=system))
    report("grant", await storage.grant(path=Path("/d"), principal="alice", level="read_write", authority=system))
    report("revoke", await storage.revoke(path=Path("/d"), principal="alice", authority=system))
    report("revoke missing (warning)", await storage.revoke(path=Path("/d"), principal="alice", authority=system))
    report("write refused (exists)", await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")], if_absent=True, authority=system))
    granted = await storage.grant(path=Path("/d"), principal="alice", level="read", authority=system)
    print("   grant extra, first row:", (granted.model_extra or {}).get("grants", [None])[0])
    await storage.close()


async def big_answer() -> None:
    print("== One 10,000-entry write at the storage seam: the answer's size, raw and compressed")
    storage = InMemoryStorage()
    entries = [Entry(path=Path(f"/batch/d{i % 100:03}/f{i:05}.txt"), content=f"body {i}\n") for i in range(10_000)]
    result = await storage.write(entries=entries, parents=True, authority=Authority.system())
    started = time.perf_counter()
    dumped = result.model_dump_json().encode()
    dumped_at = time.perf_counter()
    packed = zlib.compress(dumped, 1)
    packed_at = time.perf_counter()
    back = Result.model_validate_json(zlib.decompress(packed))
    parsed_at = time.perf_counter()
    print(f"   rows={len(result.observations)} json_bytes={len(dumped)} zlib1_bytes={len(packed)} ratio={len(dumped) / len(packed):.1f}")
    print(f"   equal_after_round_trip={back == result}")
    print(
        f"   single-run timings, informative only: dump {1000 * (dumped_at - started):.1f} ms, "
        f"zlib-1 {1000 * (packed_at - dumped_at):.1f} ms, inflate+parse {1000 * (parsed_at - packed_at):.1f} ms"
    )
    first = result.observations[0]
    print(f"   one row's fields set: {sorted(first.populated)}")
    await storage.close()


class Spy(InMemoryStorage):
    """InMemoryStorage that keeps the keyword arguments of each write it is sent."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[dict[str, Any]] = []

    async def write(self, **kwargs: Any) -> Result:  # type: ignore[override]
        self.sent.append(kwargs)
        return await super().write(**kwargs)


async def router_slices() -> None:
    print("== The same write sent twice through the router: which fields of the storage's arguments differ")
    storage = Spy()
    fs = AsyncVirtualFileSystem(storage=storage)
    for _ in range(2):
        await fs.write(path="/same.txt", content="same\n", authority=Authority.system())
    first, second = storage.sent
    differing = sorted(key for key in first if key != "entries" and first[key] != second[key])
    one = first["entries"][0].model_dump()
    two = second["entries"][0].model_dump()
    fields = sorted(key for key in one if one[key] != two[key])
    print(f"   argument names: {sorted(first)}")
    print(f"   arguments that differ: {differing}; entry fields that differ: {fields}")
    print(f"   entry fields set by the router: { {k: (type(v).__name__) for k, v in one.items() if v not in (None, '', 0)} }")
    await fs.close()


async def main() -> None:
    await storage_answers()
    await big_answer()
    await router_slices()
    print("== datetime check:", isinstance(datetime.now(), datetime))
    print("== json module default for datetime raises:", end=" ")
    try:
        json.dumps({"t": datetime.now()})
    except TypeError as exc:
        print(type(exc).__name__)


asyncio.run(main())
