"""What the router does today with a request key, and what a per-mount trait read would cost.

Run from a checkout of the same tree: ``uv run python <this file>``. It writes nothing.
"""

from __future__ import annotations

import asyncio
import inspect
from typing import Any

from vfs.base import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.ops import ALL_OPS, WRITE_GATED_OPS, Op
from vfs.params import PARAMS
from vfs.paths import Path
from vfs.results import Result
from vfs.session import AsyncSession
from vfs.storage import storage_ops
from vfs.sync import Session, VirtualFileSystem

ELEVEN = ("write", "edit", "mkdir", "delete", "restore", "copy", "move", "mkedge", "rmedge", "grant", "revoke")
FACES = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session)
VID = "0123456789abcdef0123"


class Counting:
    """A storage double that answers every verb with success and counts its calls and its trait reads."""

    name = "counting"
    description = "counting double"

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.trait_reads = 0

    def capabilities(self) -> frozenset[Op]:
        return storage_ops(self)

    def traits(self) -> dict[str, str]:
        self.trait_reads += 1
        return {"vid": "entry_version"}

    def _ok(self, op: str, kwargs: dict[str, Any]) -> Result:
        self.calls.append((op, kwargs))
        return Result(ops=(op,), observations=[])

    async def read(self, **kw: Any) -> Result: return self._ok("read", kw)
    async def stat(self, **kw: Any) -> Result: return self._ok("stat", kw)
    async def ls(self, **kw: Any) -> Result: return self._ok("ls", kw)
    async def tree(self, **kw: Any) -> Result: return self._ok("tree", kw)
    async def write(self, **kw: Any) -> Result: return self._ok("write", kw)
    async def edit(self, **kw: Any) -> Result: return self._ok("edit", kw)
    async def delete(self, **kw: Any) -> Result: return self._ok("delete", kw)
    async def restore(self, **kw: Any) -> Result: return self._ok("restore", kw)
    async def destroy(self, **kw: Any) -> Result: return self._ok("destroy", kw)
    async def mkdir(self, **kw: Any) -> Result: return self._ok("mkdir", kw)
    async def move(self, **kw: Any) -> Result: return self._ok("move", kw)
    async def copy(self, **kw: Any) -> Result: return self._ok("copy", kw)
    async def mkedge(self, **kw: Any) -> Result: return self._ok("mkedge", kw)
    async def rmedge(self, **kw: Any) -> Result: return self._ok("rmedge", kw)


def signatures() -> None:
    examined = with_key = 0
    for face in FACES:
        for op in ELEVEN:
            examined += 1
            with_key += "request_key" in inspect.signature(getattr(face, op)).parameters
    rows = sum(len(PARAMS[op]) for op in ELEVEN)
    named = sum(spec.name == "request_key" for op in ELEVEN for spec in PARAMS[op])
    print(f"signatures examined {examined}, with request_key {with_key}; table rows {rows}, naming it {named}")
    print(f"write-gated verbs outside the eleven: {sorted(WRITE_GATED_OPS - set(ELEVEN))}")
    print(f"routed ops {len(ALL_OPS)}; 'run' routed: {'run' in ALL_OPS}; 'exec' routed: {'exec' in ALL_OPS}")


async def today() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        await fs.write(path="/f", content="x", request_key="K")  # type: ignore[call-arg]
    except TypeError as exc:
        print(f"write(request_key=...) raises TypeError: {exc}")


async def gate_and_trait_counts() -> None:
    gate_calls = 0
    original = AsyncVirtualFileSystem._gate_entry

    def counted(self: AsyncVirtualFileSystem, *args: Any, **kwargs: Any) -> Result | None:
        nonlocal gate_calls
        gate_calls += 1
        return original(self, *args, **kwargs)

    AsyncVirtualFileSystem._gate_entry = counted  # type: ignore[method-assign]
    try:
        storage = Counting()
        fs = AsyncVirtualFileSystem()
        await fs.add_mount(storage, "/m")
        storage.trait_reads = 0
        entries = [Entry(path=Path(f"/m/d/f{i}.txt"), content="x") for i in range(10_000)]
        gate_calls = 0
        result = await fs.write(entries, if_vids={"/m/d/f0.txt": VID})
        print(
            f"10,000-entry write to one mount with one if_vids key: success {result.success}, "
            f"_gate_entry calls {gate_calls}, trait reads {storage.trait_reads}, storage calls {len(storage.calls)}"
        )
        storage.calls.clear()
        storage.trait_reads = 0
        gate_calls = 0
        await fs.write(entries)
        print(f"the same write with no key: _gate_entry calls {gate_calls}, trait reads {storage.trait_reads}")
    finally:
        AsyncVirtualFileSystem._gate_entry = original  # type: ignore[method-assign]


def alphabet() -> None:
    def ranged(text: str) -> bool:
        return all("!" <= ch <= "~" for ch in text)

    def printable(text: str) -> bool:
        return text.isascii() and text.isprintable() and " " not in text

    singles = [chr(code) for code in range(256)]
    accepted = sum(ranged(ch) for ch in singles)
    disagree = sum(ranged(ch) != printable(ch) for ch in singles)
    print(f"one-character strings 0..255: {accepted} accepted, {disagree} disagreements between two predicates")


async def main() -> None:
    signatures()
    await today()
    await gate_and_trait_counts()
    alphabet()


asyncio.run(main())
