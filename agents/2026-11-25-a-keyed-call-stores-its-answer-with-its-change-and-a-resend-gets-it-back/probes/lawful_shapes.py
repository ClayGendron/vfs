"""Which value shapes the eleven keyed verbs can lawfully answer with, and whether a codec that carries each gives it back equal.

Run from a checkout that holds the same tree: ``uv run python <this file>``. It writes nothing outside memory.
Part 1 walks every declared field of every model a ``Result`` can carry, from the models' own annotations, and
names the rule a codec carries it by; a leaf type with no rule is printed as ``NO RULE``. Part 2 sends keyless
calls of the eleven verbs to an ``InMemoryStorage``, the corner cases included (edge weights and distances of
``inf``, ``-inf``, ``nan``, ``-0.0`` and the extremes of a double), and walks every successful answer: each value's
exact type in each declared field, and every value in the free-form places (a ``Result``'s extras, an error's extras
and its ``data``). It prints every shape the codec refuses: a tuple, a set, a dict key that is not a ``str``, and a
value of a type outside ``dict``, ``list``, ``str``, ``int``, ``float``, ``bool``, ``None`` and ``datetime``. Part 3
round-trips every answer through a codec sketch written for the probe, not the code to build: JSON of the answer,
with each ``datetime`` in a free-form place and each non-finite ``float`` anywhere carried by its place, zlib at
level 1, and ``Result.model_validate`` after both are put back; equality is exact in type and value, a NaN equal to
a NaN and ``-0.0`` told from ``0.0``.
"""

from __future__ import annotations

import asyncio
import enum
import json
import math
import types
import typing
import zlib
from collections import Counter
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from vfs.authority import Authority
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.results import Result
from vfs.storage import ResolvedPair
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation

FREE = (dict, list, str, int, float, bool, type(None), datetime)


# ---------------------------------------------------------------------------
# Part 1: every declared field and its rule
# ---------------------------------------------------------------------------


def rule(annotation: Any, models: list[type[BaseModel]]) -> str:
    """The rule a codec carries a value of *annotation* by, or ``NO RULE``."""
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    if origin is typing.Annotated:
        return rule(args[0], models)
    if origin in (typing.Union, types.UnionType):
        return " | ".join(rule(arg, models) for arg in args)
    if origin is typing.Literal:
        return "literal: JSON text, validated back"
    if origin in (list, tuple, frozenset, set):
        inner = ", ".join(rule(arg, models) for arg in args if arg is not Ellipsis)
        return f"{origin.__name__}: JSON array, validated back as {origin.__name__} of [{inner}]"
    if origin is dict:
        return "dict[str, Any]: FREE-FORM walk"
    if annotation is type(None):
        return "None"
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if annotation not in models:
            models.append(annotation)
        return f"model {annotation.__name__}: walked"
    if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
        return f"enum {annotation.__name__}: JSON text, validated back"
    if annotation is bool:
        return "bool"
    if annotation is int:
        return "int: JSON integer"
    if annotation is float:
        return "float: JSON number when finite, else BY PLACE"
    if annotation is str:
        return "str: JSON text"
    if isinstance(annotation, type) and issubclass(annotation, str) and hasattr(annotation, "__get_pydantic_core_schema__"):
        return f"{annotation.__name__} (a str with its own pydantic schema): JSON text, validated back as {annotation.__name__}"
    if annotation is bytes:
        return "bytes: base64 text, validated back"
    if annotation is datetime:
        return "datetime: ISO 8601 text, validated back"
    if annotation is Any:
        return "Any: FREE-FORM walk"
    return f"NO RULE ({annotation!r})"


def census() -> None:
    models: list[type[BaseModel]] = [Result]
    print("== Part 1: every declared field a Result can carry, and the rule that carries it")
    seen = 0
    while seen < len(models):
        model = models[seen]
        seen += 1
        print(f"-- {model.__name__} (extra={model.model_config.get('extra', 'ignore')})")
        for name, field in model.model_fields.items():
            print(f"   {name}: {rule(field.annotation, models)}")


# ---------------------------------------------------------------------------
# Part 2: the shapes the keyless verbs answer with
# ---------------------------------------------------------------------------


def free_walk(value: Any, where: list[Any], datetimes: list[list[Any]], floats: list[list[Any]], refused: list[str]) -> None:
    """Record datetimes and non-finite floats by place, and every shape the codec refuses, below *value*."""
    kind = type(value)
    if kind is dict:
        for key, item in value.items():
            if type(key) is not str:
                refused.append(f"{where}: a {type(key).__name__} key")
            free_walk(item, [*where, key], datetimes, floats, refused)
    elif kind is list:
        for index, item in enumerate(value):
            free_walk(item, [*where, index], datetimes, floats, refused)
    elif kind is datetime:
        datetimes.append(where)
    elif kind is float and not math.isfinite(value):
        floats.append([where, repr(value)])
    elif kind not in FREE:
        refused.append(f"{where}: {kind.__name__}")


def walk_answer(result: Result) -> tuple[list[list[Any]], list[list[Any]], list[str]]:
    """The places of datetimes and non-finite floats, and the refused shapes, in one answer."""
    datetimes: list[list[Any]] = []
    floats: list[list[Any]] = []
    refused: list[str] = []
    for key, value in (result.model_extra or {}).items():
        free_walk(value, [key], datetimes, floats, refused)
    for index, error in enumerate(result.errors):
        free_walk(error.data or {}, ["errors", index, "data"], datetimes, floats, refused)
        for key, value in (error.model_extra or {}).items():
            free_walk(value, ["errors", index, key], datetimes, floats, refused)
    for index, observation in enumerate(result.observations):
        for name in ("edge_weight", "edge_distance", "score"):
            value = getattr(observation, name)
            if value is not None and not math.isfinite(value):
                floats.append([["observations", index, name], repr(value)])
        for at, match in enumerate(observation.matches or []):
            score = getattr(match, "score", None)
            if score is not None and not math.isfinite(score):
                floats.append([["observations", index, "matches", at, "score"], repr(score)])
    return datetimes, floats, refused


def field_types(result: Result, tally: Counter[str]) -> None:
    """Count each declared field's exact value type across *result*."""
    for name in Result.model_fields:
        tally[f"Result.{name}: {type(getattr(result, name)).__name__}"] += 1
    for observation in result.observations:
        for name in type(observation).model_fields:
            value = getattr(observation, name)
            if value is not None:
                tally[f"Observation.{name}: {type(value).__name__}"] += 1
    for error in result.errors:
        for name in type(error).model_fields:
            value = getattr(error, name)
            if value is not None:
                tally[f"ResultError.{name}: {type(value).__name__}"] += 1


# ---------------------------------------------------------------------------
# Part 3: the codec sketch
# ---------------------------------------------------------------------------


def put(tree: Any, place: list[Any], value: Any) -> None:
    *parents, last = place
    for step in parents:
        tree = tree[step]
    tree[last] = value


def encode(result: Result) -> bytes:
    datetimes, floats, refused = walk_answer(result)
    if refused:
        raise ValueError(f"refused: {refused}")
    header = json.dumps({"datetimes": datetimes, "floats": floats})
    body = '{"format":1,"places":' + header + ',"result":' + result.model_dump_json() + "}"
    return zlib.compress(body.encode(), 1)


def decode(packed: bytes) -> Result:
    document = json.loads(zlib.decompress(packed))
    tree = document["result"]
    for place in document["places"]["datetimes"]:
        node = tree
        for step in place[:-1]:
            node = node[step]
        node[place[-1]] = datetime.fromisoformat(node[place[-1]])
    for place, spelling in document["places"]["floats"]:
        put(tree, place, float(spelling))
    return Result.model_validate(tree)


def same(a: Any, b: Any) -> bool:
    """Equal in exact type and value, a NaN equal to a NaN and the sign of a zero kept."""
    if type(a) is not type(b):
        return False
    if isinstance(a, BaseModel):
        return same(a.__dict__, b.__dict__) and same(a.model_extra or {}, b.model_extra or {})
    if type(a) is float:
        return (math.isnan(a) and math.isnan(b)) or (a == b and math.copysign(1, a) == math.copysign(1, b))
    if type(a) is dict:
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if type(a) in (list, tuple):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    return a == b


def plain_same(a: Result, b: Result) -> bool:
    """Whether a plain JSON round trip, with no places carried, gives the answer back equal."""
    return same(a, b)


async def main() -> None:
    census()
    storage = InMemoryStorage()
    system = Authority.system()

    def edge(weight: float | None = None, distance: float | None = None, kind: str = "cites") -> Edge:
        return Edge(source=Path("/a.txt"), target=Path("/b.txt"), edge_type=kind, weight=weight, distance=distance)

    def entry(path: str, content: str | None = None, **fields: Any) -> Entry:
        return Entry(path=Path(path), content=content, **fields)

    calls: list[tuple[str, Any]] = [
        ("write one", lambda: storage.write(entries=[entry("/a.txt", "one\n")], authority=system)),
        ("write two, one with a mime type", lambda: storage.write(entries=[entry("/b.txt", "b\n"), entry("/c.md", "# c\n", mime_type="text/markdown")], authority=system)),
        ("write bytes", lambda: storage.write(entries=[Entry(path=Path("/bin.dat"), data=b"\x00\xff\x10")], authority=system)),
        ("write overwrite", lambda: storage.write(entries=[entry("/a.txt", "one\ntwo\n")], authority=system)),
        ("write unchanged", lambda: storage.write(entries=[entry("/a.txt", "one\ntwo\n")], authority=system)),
        ("write append", lambda: storage.write(entries=[entry("/a.txt", "three\n")], append=True, authority=system)),
        ("write if_absent new", lambda: storage.write(entries=[entry("/new.txt", "n\n")], if_absent=True, authority=system)),
        ("write parents", lambda: storage.write(entries=[entry("/d/e/f.txt", "f\n")], parents=True, authority=system)),
        ("write create and overwrite", lambda: storage.write(entries=[entry("/g.txt", "g\n"), entry("/b.txt", "b2\n")], authority=system)),
        ("edit", lambda: storage.edit(path=Path("/a.txt"), edits=[EditOperation("three", "four")], authority=system)),
        ("edit replace_all", lambda: storage.edit(path=Path("/a.txt"), edits=[EditOperation("o", "0", True)], authority=system)),
        ("mkdir", lambda: storage.mkdir(path=Path("/m"), authority=system)),
        ("mkdir parents", lambda: storage.mkdir(path=Path("/p/q/r"), parents=True, authority=system)),
        ("mkdir exist_ok existing", lambda: storage.mkdir(path=Path("/m"), exist_ok=True, authority=system)),
        ("copy file", lambda: storage.copy(operations=[ResolvedPair(Path("/g.txt"), Path("/m/g.txt"))], authority=system)),
        ("copy directory", lambda: storage.copy(operations=[ResolvedPair(Path("/d"), Path("/d2"))], authority=system)),
        ("move file", lambda: storage.move(operations=[ResolvedPair(Path("/m/g.txt"), Path("/m/h.txt"))], authority=system)),
        ("move directory", lambda: storage.move(operations=[ResolvedPair(Path("/d2"), Path("/d3"))], authority=system)),
        ("mkedge plain", lambda: storage.mkedge(edges=[edge(kind="plain")], authority=system)),
        ("mkedge finite", lambda: storage.mkedge(edges=[edge(0.5, 2.0)], authority=system)),
        ("mkedge -0.0 and extremes", lambda: storage.mkedge(edges=[edge(-0.0, 1.7976931348623157e308, "ext"), edge(5e-324, -1e-300, "tiny")], authority=system)),
        ("mkedge inf and -inf", lambda: storage.mkedge(edges=[edge(math.inf, -math.inf, "inf")], authority=system)),
        ("mkedge nan", lambda: storage.mkedge(edges=[edge(math.nan, None, "nan")], authority=system)),
        ("mkedge provenance agent", lambda: storage.mkedge(edges=[edge(1.0, None, "byagent")], provenance="agent", authority=system)),
        ("rmedge finite", lambda: storage.rmedge(edges=[edge(0.5, 2.0)], authority=system)),
        ("rmedge inf", lambda: storage.rmedge(edges=[edge(math.inf, -math.inf, "inf")], authority=system)),
        ("rmedge nan", lambda: storage.rmedge(edges=[edge(math.nan, None, "nan")], authority=system)),
        ("rmedge missing", lambda: storage.rmedge(edges=[edge(0.5, 2.0)], authority=system)),
        ("delete file", lambda: storage.delete(path=Path("/new.txt"), authority=system)),
        ("delete directory cascade", lambda: storage.delete(path=Path("/d3"), authority=system)),
        ("restore file", lambda: storage.restore(path=Path("/new.txt"), authority=system)),
        ("grant", lambda: storage.grant(path=Path("/m"), principal="alice", level="read", authority=system)),
        ("grant replaces a level", lambda: storage.grant(path=Path("/m"), principal="alice", level="read_write", authority=system)),
        ("revoke", lambda: storage.revoke(path=Path("/m"), principal="alice", authority=system)),
        ("revoke missing", lambda: storage.revoke(path=Path("/m"), principal="alice", authority=system)),
    ]
    tally: Counter[str] = Counter()
    print("\n== Part 2 and 3: each keyless call, its free-form shapes, and the codec sketch")
    refused_total = 0
    for name, call in calls:
        result = await call()
        if not result.success:
            print(f"{name:34} success=False kinds={[e.kind for e in result.errors]} (not kept, not walked)")
            continue
        field_types(result, tally)
        datetimes, floats, refused = walk_answer(result)
        refused_total += len(refused)
        plain = Result.model_validate_json(result.model_dump_json())
        back = decode(encode(result)) if not refused else None
        print(
            f"{name:34} records={[str(e.kind) for e in result.errors]} datetimes={datetimes} floats={floats} "
            f"refused={refused} plain_json_same={plain_same(result, plain)} codec_same={back is not None and same(result, back)}"
        )
    print(f"\n== refused shapes over every successful answer: {refused_total}")
    print("== exact types seen in declared fields (field: type, count)")
    for key in sorted(tally):
        print(f"   {key}: {tally[key]}")
    await storage.close()


asyncio.run(main())
