"""What part 7's rules write for a call's arguments, and what building it costs.

Run from the repository root:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_7_what_a_calls_arguments_are_written_as.py``

The probe holds a stand-in for the function part 7 specifies. It reads each argument's kind from the tree's own
parameter table, ``vfs.params.PARAMS``, and writes it by the rule for that kind: a number as itself, kept text
cut at the bound, a body as its size, a collection as its length and its first sixteen elements. When the whole
passes the bound, every kept text is cut at half the length, and half again, until it fits. It then runs
the stand-in on six calls, prints what it wrote, checks that no body is in it, and times it. The stand-in is
not the tree's code and is not copied into it.

The clock is read here because this is a probe, and no test asserts on it.
"""

import json
import statistics
import sys
import time
from collections.abc import Mapping
from itertools import islice

sys.path.insert(0, ".")

from vfs.params import PARAMS
from vfs.storage.replace import EditOperation

BOUND = 8_192
FIRST = 16
LEAST = 64
BODIES = {("write", "content"), ("edit", "old"), ("edit", "new")}
IN_COLUMNS = {"path", "path_seq", "pairs", "edges", "entries", "authority", "request_key"}
SECRET = "sk-secret-0123456789"


def text(item: str, limit: int) -> object:
    """Kept text: itself when it fits *limit*, else its first characters and its whole length."""
    return item if len(item) <= limit else {"cut": item[:limit], "chars": len(item)}


def value(item: object, limit: int, depth: int = 0) -> object:
    """One value of a tool's own arguments, as given, one level of collection deep."""
    if item is None or isinstance(item, (bool, int, float)):
        return item
    if isinstance(item, str):
        return text(item, limit)
    if isinstance(item, (bytes, bytearray)):
        return {"bytes": len(item)}
    if isinstance(item, Mapping):
        if depth:
            return {"type": type(item).__name__, "length": len(item)}
        pairs = [[text(str(k), limit), value(v, limit, 1)] for k, v in islice(item.items(), FIRST)]
        return {"length": len(item), "first": pairs}
    if isinstance(item, (list, tuple, set, frozenset)):
        if depth:
            return {"type": type(item).__name__, "length": len(item)}
        return {"length": len(item), "first": [value(v, limit, 1) for v in islice(item, FIRST)]}
    return {"type": type(item).__name__}


def written(op: str, name: str, kind: str, item: object, limit: int) -> object:
    """One argument of *op*, by the rule for its kind."""
    if kind in ("bool", "int", "vid", "version_key"):
        return item
    if kind == "str":
        return {"chars": len(item)} if (op, name) in BODIES else text(item, limit)  # ty: ignore
    if kind == "bytes":
        return {"bytes": len(item)}  # ty: ignore
    if kind == "range":
        return list(item)  # ty: ignore
    if kind in ("str_seq", "str_set"):
        first = sorted(item)[:FIRST] if isinstance(item, (set, frozenset)) else islice(item, FIRST)  # ty: ignore
        return {"length": len(item), "first": [text(word, limit) for word in first]}  # ty: ignore
    if kind == "vids":
        return {"length": len(item), "first": [[k, v] for k, v in islice(item.items(), FIRST)]}  # ty: ignore
    if kind == "str_map":
        pairs = [[text(k, limit), {"chars": len(v)}] for k, v in islice(item.items(), FIRST)]  # ty: ignore
        return {"length": len(item), "first": pairs}  # ty: ignore
    if kind == "edits":
        shown = [
            {"old": {"chars": len(e.old)}, "new": {"chars": len(e.new)}, "replace_all": e.replace_all}
            for e in islice(item, FIRST)  # ty: ignore
        ]
        return {"length": len(item), "first": shown}  # ty: ignore
    if kind == "dict":
        return value(item, limit)
    raise AssertionError(kind)


def arguments(op: str, call: Mapping[str, object]) -> tuple[str, bool]:
    """The JSON of *call*'s arguments under the bound, and whether any text was cut or left out to fit."""
    kinds = {row.name: row.kind for row in PARAMS[op]}  # ty: ignore
    given = {name: item for name, item in call.items() if item is not None and kinds[name] not in IN_COLUMNS}
    limit = BOUND
    while True:
        out = {name: written(op, name, kinds[name], item, limit) for name, item in given.items()}
        made = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        if len(made) <= BOUND or limit <= LEAST:
            break
        limit //= 2
    while len(made) > BOUND:
        longest = max(out, key=lambda name: len(json.dumps(out[name], ensure_ascii=False)))
        out[longest] = {"omitted_chars": len(json.dumps(out[longest], ensure_ascii=False))}
        made = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    return made, limit < BOUND or '"cut":' in made


BODY = "the body of a file, which no row may hold. " * 2_500
CALLS: list[tuple[str, str, dict[str, object]]] = [
    ("a read of one file", "read", {"path": "/work/a.md", "columns": frozenset({"content", "vid"}), "verify": True}),
    ("a grep with a 20,000-character pattern", "grep", {"pattern": "x" * 20_000, "paths": ["/work"], "ext": ["md"]}),
    (
        "a write of 10,000 entries with 10,000 vids",
        "write",
        {"entries": [object()] * 10_000, "if_vids": {f"/etl/f-{n:05d}.md": f"v{n:019d}" for n in range(10_000)}},
    ),
    ("a write of one body of 107,500 characters", "write", {"path": "/work/a.md", "content": BODY, "if_absent": True}),
    (
        "an edit of three operations",
        "edit",
        {"path": "/work/a.md", "edits": [EditOperation(old=BODY[:900], new=BODY[:1200]) for _ in range(3)]},
    ),
    (
        "an exec with a megabyte argument, 50,000 items and a secret in its environment",
        "exec",
        {
            "path": "/.agents/tools/summarise",
            "arguments": {"text": "t" * 1_000_000, "ids": list(range(50_000)), "mode": "short", "deep": {"a": [1, 2]}},
            "stdin": BODY.encode(),
            "env": {"API_KEY": SECRET, "LANG": "C"},
        },
    ),
]


def main() -> None:
    for label, op, call in CALLS:
        text, clipped = arguments(op, call)
        times = []
        for _ in range(200):
            began = time.perf_counter()
            arguments(op, call)
            times.append((time.perf_counter() - began) * 1e6)
        assert "the body of a file" not in text, label
        assert SECRET not in text, label
        shown = text if len(text) <= 420 else f"{text[:300]} … {text[-100:]}"
        print(f"\n### {label}\n")
        print(f"- {len(text):,} characters, clipped {str(clipped).lower()}, median {statistics.median(times):.1f} microseconds.")
        print(f"- `{shown}`")


if __name__ == "__main__":
    main()
