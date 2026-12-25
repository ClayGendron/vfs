"""List every public name with no docstring of its own, over the five modules of the surface.

A name counts when it is in the ``__all__`` of ``vfs``, ``vfs.storage``, ``vfs.mcp``, ``vfs.embedding`` or
``vfs.rendering``, or in what an exported module lists, or is a public method or property of such a class. A field is
counted apart, by whether its class's docstring names it. Special methods and ``model_config`` are left out. The source
is read with griffe, so nothing is imported.
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))

import docs_export as docs  # noqa: E402
import griffe  # noqa: E402

SURFACE = ("", "storage", "mcp", "embedding", "rendering")
loaded = griffe.load("vfs", search_paths=[str(REPO / "src")])
hidden = {"vfs.base.AsyncVirtualFileSystem": docs._line_methods(REPO / "src/vfs/ops.py")}
counts: Counter[str] = Counter()
bare: dict[str, list[str]] = defaultdict(list)
unnamed: dict[str, list[str]] = defaultdict(list)
seen: set[str] = set()


def documented(thing: griffe.Object) -> bool:
    return bool(thing.docstring and thing.docstring.value.strip())


def visit(name: str, thing: griffe.Object, holder: griffe.Object | None) -> None:
    if thing.path in seen:
        return
    seen.add(thing.path)
    if holder is None or holder.is_module:
        kind = "name"
    elif thing.is_function:
        kind = "method"
    elif "property" in thing.labels:
        kind = "property"
    elif thing.is_class:
        kind = "name"
    else:
        kind = "field"
    counts[kind] += 1
    if kind == "field":
        own = documented(thing)
        if not own and not re.search(rf"\b{re.escape(thing.name)}\b", holder.docstring.value if holder.docstring else ""):
            unnamed[holder.name].append(thing.name)
    elif not documented(thing):
        bare[kind].append(name)
    if thing.is_class or thing.is_module:
        for member in docs._public_members(thing, hidden=hidden):
            if not member.name.startswith("_") and member.name != "model_config":
                visit(f"{name}.{member.name}", member, thing)


for module in SURFACE:
    root = loaded[module] if module else loaded
    before = Counter({k: len(v) for k, v in bare.items()})
    start = len(seen)
    for name in root.exports:
        try:
            member = root.members[str(name)]
            thing = member.final_target if member.is_alias else member
        except (KeyError, griffe.AliasResolutionError) as error:
            print(f"cannot read {module}.{name}: {error}")
            continue
        # ``vfs.mcp`` exports a function named as the module that defines it, and griffe answers the module.
        if module and thing.is_module and str(name) in thing.members:
            thing = thing.members[str(name)]
        visit(f"{module}.{name}".lstrip("."), thing, None)
    added = Counter({k: len(v) for k, v in bare.items()}) - before
    print(f"- `vfs{'.' if module else ''}{module}`: {len(root.exports)} names, {len(seen) - start} things not met before, with no docstring {dict(added)}")

print(f"\nseen {dict(counts)}; with no docstring {({k: len(v) for k, v in bare.items()})}\n")
for kind, names in bare.items():
    by = defaultdict(list)
    for name in names:
        holder, _, last = name.rpartition(".")
        by[holder or "(top)"].append(last)
    print(f"## {kind}\n")
    for holder, lasts in by.items():
        print(f"- `{holder}` {len(lasts)}: {', '.join(lasts)}")
    print()
print(f"## Fields named neither by a docstring of their own nor by their class: {sum(map(len, unnamed.values()))}\n")
for holder, fields in sorted(unnamed.items(), key=lambda pair: -len(pair[1])):
    print(f"- `{holder}` {len(fields)}: {', '.join(fields)}")
