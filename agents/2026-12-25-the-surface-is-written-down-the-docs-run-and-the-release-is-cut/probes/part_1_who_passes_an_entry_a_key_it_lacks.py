"""Find each literal ``Entry(...)`` or ``Edge(...)`` with a keyword the model lacks, and what a dump validates back to."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import vfs
from vfs import Edge, Entry

REPO = Path(__file__).resolve().parents[3]
MODELS = {"Entry": Entry, "Edge": Edge}
FENCE = re.compile(r"^```python\n(.*?)^```", re.MULTILINE | re.DOTALL)


def sources() -> list[tuple[str, str]]:
    found = [(str(p.relative_to(REPO)), p.read_text()) for d in ("src", "tests") for p in (REPO / d).rglob("*.py")]
    for page in (REPO / "documentation").rglob("*.md"):
        found += [(str(page.relative_to(REPO)), block) for block in FENCE.findall(page.read_text())]
    return found


calls = dict.fromkeys(MODELS, 0)
unknown: list[str] = []
for where, text in sources():
    try:
        tree = ast.parse(text)
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MODELS:
            calls[node.func.id] += 1
            fields = MODELS[node.func.id].model_fields
            extra = [k.arg for k in node.keywords if k.arg is not None and k.arg not in fields]
            unknown += [f"{where}:{node.lineno} {node.func.id} {extra}"] if extra else []

print(f"- `Op` in `vfs.__all__`: {'Op' in vfs.__all__}")
print(f"- literal constructions read: {calls}; with a keyword the model lacks: {len(unknown)}")
for line in unknown:
    print(f"    - {line}")
print("- `Entry(path='/a.md', flavour=1)` builds:", Entry(path="/a.md", flavour=1).path)  # ty: ignore
print("- `Edge(..., flavour=1)` builds:", Edge(source="/a", target="/b", edge_type="x", flavour=1).edge_type)  # ty: ignore
for name, thing in (("Entry", Entry(path="/a.md", content="x")), ("Edge", Edge(source="/a", target="/b", edge_type="x"))):
    lacks = sorted(set(thing.model_dump()) - set(type(thing).model_fields))
    print(f"- keys of a dump of `{name}` that are no field: {lacks}")
    forbid = type(name + "Strict", (type(thing),), {"model_config": {"extra": "forbid"}, "__module__": __name__})
    try:
        forbid.model_validate(thing.model_dump())
        print(f"    - with `extra=\"forbid\"` the dump validates back")
    except ValueError as refused:
        print(f"    - with `extra=\"forbid\"` the dump is refused: {type(refused).__name__}, {refused.errors()[0]['type']}")  # ty: ignore
