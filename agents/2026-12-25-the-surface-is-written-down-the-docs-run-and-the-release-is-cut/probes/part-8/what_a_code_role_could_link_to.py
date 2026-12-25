"""Prototype the export's links: how many code roles of the public docstrings name a public thing with a place on a page.

It reads the source through ``scripts/docs_export.py`` and changes nothing. It also prints the first line of every
kernel method that another class restates with no docstring, since a restated method would open with that line.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))

import docs_export as docs  # noqa: E402
import griffe  # noqa: E402

SOURCE, PAGES = REPO / "src", REPO / "documentation"
names = docs.public_names(SOURCE / "vfs/__init__.py")
api, _ = docs._api_and_internal(docs.api_blocks(PAGES, "vfs"))
loaded = griffe.load("vfs", search_paths=[str(SOURCE)])
resolved = {name: docs._resolved(loaded, name, "vfs") for name in names}
hidden = {"vfs.base.AsyncVirtualFileSystem": docs._line_methods(SOURCE / "vfs/ops.py")}


def route(page: str) -> str:
    return "/" + page.removesuffix(".md").removesuffix("/index")


places: dict[str, str] = {}
public: list[tuple[str, griffe.Object, str]] = []


def place(name: str, target: griffe.Object, page: str, owner: str) -> None:
    public.append((name, target, owner))
    href = f"{route(page)}#vfs.{name}"
    places.setdefault(name, href)
    places.setdefault(target.path.removeprefix("vfs."), href)
    if target.is_class or target.is_module:
        for member in docs._public_members(target, hidden=hidden):
            if member.path in {t.path for t in resolved.values()}:
                continue
            place(f"{name}.{member.name}", member, page, name)


for name, target in resolved.items():
    place(name, target, api[name][0], name)

seen: Counter[str] = Counter()
missed: Counter[str] = Counter()
for name, target, owner in public:
    for role in docs.CODE_ROLE.finditer(target.docstring.value if target.docstring else ""):
        wanted = docs._text_and_target(role["body"])[1].lstrip("~").removeprefix("vfs.")
        if wanted in places:
            seen["by its name or its path"] += 1
        elif f"{owner}.{wanted}" in places:
            seen["as a member of the class it stands in"] += 1
        else:
            seen["nowhere on a page"] += 1
            missed[role["body"]] += 1
print("## Code roles in public docstrings, by how the name is found\n")
for how, count in seen.items():
    print(f"- {how}: {count}")
print("\n## Named and on no page\n")
print(", ".join(f"`{body}` {count}" for body, count in missed.most_common()))

print("\n## The first line of each kernel method restated with no docstring\n")
kernel = resolved["AsyncVirtualFileSystem"]
bare: dict[str, list[str]] = {}
for face in ("VirtualFileSystem", "AsyncSession", "Session", "AsyncToolContext", "ToolContext", "DatabaseStorage"):
    for member in docs._public_members(resolved[face]):
        if not member.name.startswith("_") and member.is_function and not member.docstring:
            bare.setdefault(member.name, []).append(face)
for method, faces in bare.items():
    doc = kernel.members[method].docstring if method in kernel.members else None
    first = doc.value.splitlines()[0] if doc else "NONE"
    print(f"- `{method}` ({len(faces)}): {first}")
print(f"\nmethods {len(bare)}, restatements {sum(map(len, bare.values()))}")
print("first lines with no full stop:", [m for m in bare if m in kernel.members and not re.search(r"\.$", kernel.members[m].docstring.value.splitlines()[0])])

index = (PAGES / "reference/python-api/index.md").read_text(encoding="utf-8")
linked = Counter(re.findall(r"^- .*$", index, re.M) and re.findall(r"#vfs\.([\w.]+)\)", index))
print("\n## The index page of the Python API\n")
print(f"- names linked: {len(set(linked) & set(names))} of {len(names)}")
print(f"- linked twice: {[n for n, c in linked.items() if c > 1]}")
print(f"- not linked: {[n for n in names if n not in linked]}")
