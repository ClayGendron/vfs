"""Whether the answer codec decision 8 names keeps every keyed verb's answer equal, and what a fingerprint costs.

Run from a checkout that holds the same tree: ``uv run python <this file>``. It writes nothing outside memory.
The codec here is a sketch written for the probe, not the code to build: JSON of the answer, the places of
its datetimes in the untyped parts beside it, zlib at level 1, and ``Result.model_validate`` after the
datetimes are put back. Every call is keyless.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import zlib
from datetime import datetime
from typing import Any

from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import Result
from vfs.storage import ResolvedPair
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation

PLAIN = (str, int, float, bool, type(None))


def places(value: Any, where: list[Any], found: list[list[Any]], foreign: list[str]) -> None:
    """Record each datetime below *value* by its place, and each leaf of any other non-JSON type."""
    if type(value) is dict:
        for key, item in value.items():
            places(item, [*where, key], found, foreign)
    elif type(value) in (list, tuple):
        for index, item in enumerate(value):
            places(item, [*where, index], found, foreign)
    elif isinstance(value, datetime):
        found.append(where)
    elif type(value) not in PLAIN:
        foreign.append(f"{where}: {type(value).__name__}")


def encode(result: Result) -> tuple[bytes, list[str]]:
    found: list[list[Any]] = []
    foreign: list[str] = []
    for key, value in (result.model_extra or {}).items():
        places(value, [key], found, foreign)
    for index, error in enumerate(result.errors):
        places(error.data or {}, ["errors", index, "data"], found, foreign)
    body = b'{"format":1,"datetimes":' + json.dumps(found).encode() + b',"result":' + result.model_dump_json().encode() + b"}"
    return zlib.compress(body, 1), foreign


def decode(packed: bytes) -> Result:
    document = json.loads(zlib.decompress(packed))
    tree = document["result"]
    for place in document["datetimes"]:
        *parents, last = place
        node = tree
        for step in parents:
            node = node[step]
        node[last] = datetime.fromisoformat(node[last])
    return Result.model_validate(tree)


def same(first: Result, second: Result) -> bool:
    """Equal as models, every observation's mask equal, and every extra and error the same in type and value."""
    masks = [o.populated for o in first.observations] == [o.populated for o in second.observations]
    extras = repr(first.model_extra) == repr(second.model_extra)
    errors = [(e.kind, e.severity, e.path, e.data, e.retryable) for e in first.errors] == [
        (e.kind, e.severity, e.path, e.data, e.retryable) for e in second.errors
    ]
    return first == second and masks and extras and errors


async def main() -> None:
    storage = InMemoryStorage()
    system = Authority.system()
    edge = Edge(source=Path("/a.txt"), target=Path("/d/c.txt"), edge_type="cites", weight=0.5)
    calls = [
        ("write", lambda: storage.write(entries=[Entry(path=Path("/a.txt"), content="one\n")], authority=system)),
        ("write unchanged", lambda: storage.write(entries=[Entry(path=Path("/a.txt"), content="one\n")], authority=system)),
        ("write append", lambda: storage.write(entries=[Entry(path=Path("/a.txt"), content="two\n")], append=True, authority=system)),
        ("edit", lambda: storage.edit(path=Path("/a.txt"), edits=[EditOperation("two", "three")], authority=system)),
        ("mkdir", lambda: storage.mkdir(path=Path("/d"), authority=system)),
        ("copy", lambda: storage.copy(operations=[ResolvedPair(Path("/a.txt"), Path("/d/b.txt"))], authority=system)),
        ("move", lambda: storage.move(operations=[ResolvedPair(Path("/d/b.txt"), Path("/d/c.txt"))], authority=system)),
        ("mkedge", lambda: storage.mkedge(edges=[edge], authority=system)),
        ("rmedge", lambda: storage.rmedge(edges=[edge], authority=system)),
        ("rmedge missing", lambda: storage.rmedge(edges=[edge], authority=system)),
        ("delete", lambda: storage.delete(path=Path("/d/c.txt"), authority=system)),
        ("restore", lambda: storage.restore(path=Path("/d/c.txt"), authority=system)),
        ("grant", lambda: storage.grant(path=Path("/d"), principal="alice", level="read_write", authority=system)),
        ("revoke", lambda: storage.revoke(path=Path("/d"), principal="alice", authority=system)),
        ("revoke missing", lambda: storage.revoke(path=Path("/d"), principal="alice", authority=system)),
    ]
    print("== The codec over each keyed verb's answer")
    for name, call in calls:
        result = await call()
        packed, foreign = encode(result)
        print(f"{name:16} success={result.success!s:5} packed_bytes={len(packed):5} same_after_codec={same(result, decode(packed))} foreign={foreign}")
    entries = [Entry(path=Path(f"/batch/d{i % 100:03}/f{i:05}.txt"), content=f"body {i}\n") for i in range(10_000)]
    big = await storage.write(entries=entries, parents=True, authority=system)
    packed, foreign = encode(big)
    print(f"== 10,000-entry write: packed_bytes={len(packed)} same_after_codec={same(big, decode(packed))} foreign={foreign}")
    canonical = json.dumps(
        ["vfs.call.1", "write", {"entries": [e.model_dump(mode="json", exclude={"content", "data", "lines", "size_bytes", "created_at", "updated_at", "deleted_at"}) for e in entries]}],
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    ).encode()
    print(f"== the canonical text a 10,000-entry write's fingerprint hashes: {len(canonical)} bytes; digest {hashlib.sha256(canonical).hexdigest()[:16]}...")
    await storage.close()


asyncio.run(main())
