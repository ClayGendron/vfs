"""Print what each verb answers when one argument holds a value of a wrong type or an odd value of the right one.

The arguments are read from the router's own table, so none is left out. SQLite in a file.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections import Counter, defaultdict
from typing import Any

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.ops import ALL_OPS
from vfs.params import PARAMS
from vfs.storage.backends.sqlite import SQLiteStorage

SURROGATE = "a\ud800"
OBJECT = object()
WRONG = {
    "3": 3, "1.5": 1.5, "nan": float("nan"), "True": True, "b'x'": b"x", "object": OBJECT, "[3]": [3], "(None,)": (None,),
    "[[]]": [[]], "[('/a.txt',)]": [("/a.txt",)], "{3: 3}": {3: 3}, "{'a': 3}": {"a": 3}, "{3}": {3}, "10**30": 10**30, "-1": -1,
}
ODD = {
    "''": "", "NUL": "a\x00b", "surrogate": SURROGATE, "[surrogate]": (SURROGATE,), "[NUL]": ("a\x00b",), "['']": ("",),
    "long": "a" * 20_000, "deep": "/a" * 5_000, "open [": "[", "open {": "{", "{surrogate key}": {SURROGATE: "x"},
}
A, B = "/a.txt", "/b.txt"
LAWFUL: dict[str, dict[str, Any]] = {
    "read": {"path": A}, "stat": {"path": A}, "ls": {"path": "/"}, "tree": {"path": "/"}, "versions": {"path": A},
    "glob": {"pattern": "**"}, "grep": {"pattern": "hello"}, "search": {"query": "hello"},
    "traverse": {"method": "outbound", "path": A}, "write": {"path": A, "content": "hello"}, "edit": {"path": A, "old": "h", "new": "y"},
    "mkdir": {"path": "/d"}, "delete": {"path": "/none"}, "restore": {"path": "/trash/none"}, "destroy": {"path": "/trash/none"},
    "chmod": {"path": A, "executable": False}, "move": {"src": A, "dest": "/none/x"}, "copy": {"src": A, "dest": "/none/x"},
    "mkedge": {"source": A, "target": B, "edge_type": "refs"}, "rmedge": {"source": A, "target": B, "edge_type": "refs"},
    "accept_body": {"path": A}, "grant": {"path": A, "principal": "ann", "level": "read"}, "revoke": {"path": A, "principal": "ann"},
    "grants": {"path": A}, "set_posture": {"path": A, "posture": "read"}, "add_member": {"group": "group:staff", "member": "ann"},
    "remove_member": {"group": "group:staff", "member": "ann"}, "exec": {"path": "/s.sh"},
}
# The values of the first table that are of the right type for an argument of these kinds.
RIGHT = {"bool": {"True"}, "int": {"3", "10**30", "-1"}, "bytes": {"b'x'"}, "dict": {"{3: 3}", "{'a': 3}"}}
ANN = Authority.of(Principal("ann"))
BATCH = {"paths": ("path",), "entries": ("path", "content"), "edits": ("old", "new"), "moves": ("src", "dest"), "copies": ("src", "dest"),
         "edges": ("source", "target", "edge_type")}


def caller(op: str) -> Authority:
    """The caller of *op*: a line never runs as the system actor."""
    return ANN if op == "exec" else Authority.system()


def told(answer: Any) -> str:
    """The kind of the first refusal of an answer, or that it was served."""
    return "served" if answer.success else answer.errors[0].kind.value


async def main() -> None:
    raised: dict[str, list[str]] = defaultdict(list)
    answered: Counter[str] = Counter()
    other: dict[str, list[str]] = defaultdict(list)
    calls = 0
    with tempfile.TemporaryDirectory() as folder:
        fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=f"{folder}/a.db"))
        await fs.write(entries=[Entry(path=A, content="hello"), Entry(path=B, content="b")], authority=Authority.system())
        print("ops with no lawful call here:", sorted(ALL_OPS - set(LAWFUL)))
        await fs.write(path="/s.sh", content="#!/bin/bash\necho hi\n", executable=True, authority=Authority.system())
        await fs.grant("/s.sh", "ann", "contribute", authority=Authority.system())
        base = {op: await getattr(fs, op)(authority=caller(op), **LAWFUL[op]) for op in sorted(ALL_OPS)}
        print("the lawful calls:", {op: told(a) for op, a in base.items()})
        for op in sorted(ALL_OPS):
            for spec in PARAMS[op]:
                for sort, values in (("wrong type", WRONG), ("odd value", ODD)):
                    for label, value in values.items():
                        if label in RIGHT.get(spec.kind, ()):
                            continue
                        call = {k: v for k, v in LAWFUL[op].items() if k not in BATCH.get(spec.name, ())}
                        call = {"authority": caller(op), **call, spec.name: value}
                        calls += 1
                        try:
                            answer = await getattr(fs, op)(**call)
                        except Exception as error:  # the probe's question is what escapes
                            raised[f"{sort}: {op} {spec.name} ({spec.kind}): {type(error).__name__}"].append(label)
                            continue
                        kind = told(answer)
                        answered[kind] += 1
                        if not kind.startswith("vfs.invalid"):
                            other[f"{sort}: {op} {spec.name} ({spec.kind}): {kind}"].append(label)
        await fs.close()
    print("calls:", calls, "; answers by first kind:", dict(sorted(answered.items())))
    print("raised:", sum(map(len, raised.values())))
    for where, labels in sorted(raised.items()):
        print(f"- {where}: {', '.join(labels)}")
    print("answered otherwise than `vfs.invalid`:", sum(map(len, other.values())))
    for where, labels in sorted(other.items()):
        print(f"- {where}: {', '.join(labels)}")


asyncio.run(main())
