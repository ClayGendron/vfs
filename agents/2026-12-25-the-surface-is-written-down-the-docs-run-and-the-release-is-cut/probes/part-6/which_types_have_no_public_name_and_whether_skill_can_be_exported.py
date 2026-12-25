"""Which package types a listed signature names that no listed module exports, and what the docs export says to Skill.

    uv run python <this file>

`scripts/docs_export.py` refuses such a type under `vfs.__all__`. Nothing asks it of `vfs.storage` or `vfs.mcp`.
"""

from __future__ import annotations

import importlib.util
import inspect
import shutil
import tempfile
from pathlib import Path

import griffe

import vfs

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("docs_export", ROOT / "scripts" / "docs_export.py")
docs_export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_export)
loaded = griffe.load("vfs", search_paths=[str(ROOT / "src")])
MODULES = ("", "embedding", "mcp", "permissions", "storage.ranking", "rendering", "rerank", "storage")


def follow(member):
    return member.final_target if isinstance(member, griffe.Alias) else member


surface = {}
for module in MODULES:
    place = follow(loaded[module]) if module else loaded
    for name in map(str, place.exports):
        target = follow(place.members[name])
        if target.is_module and name == "serve":
            target = loaded["mcp.serve.serve"]
        surface.setdefault(target.path, (f"{place.path}.{name}", target))
book = docs_export._Book("vfs", loaded, {}, {}, frozenset(), {}, {}, {}, {})
holes: dict[str, set[str]] = {}
for name, target in surface.values():
    if target.is_module:
        continue
    for holder, annotation in docs_export._annotations(name, target):
        for named in docs_export._package_types(annotation, book):
            reached = any(named.path == path or named.path.startswith(f"{path}.") for path, (_, t) in surface.items() if not t.is_module)
            if not reached:
                holes.setdefault(named.path, set()).add(holder)
print(f"{len(surface)} objects listed; {len(holes)} types with no public name")
for path, holders in sorted(holes.items()):
    print(f"  {path}, named by {len(holders)}: {', '.join(sorted(holders)[:2])}")


def exported_with(names: tuple[str, ...]) -> str:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        shutil.copytree(ROOT / "src/vfs", work / "src/vfs", ignore=shutil.ignore_patterns("__pycache__", "*.so"))
        shutil.copytree(ROOT / "documentation", work / "documentation")
        init, page = work / "src/vfs/__init__.py", work / "documentation/reference/python-api/skills.md"
        text = init.read_text()
        text = text.replace("import ManifestFault, ManifestHead,", f"import {', '.join(n for n in names if n.startswith('Skill'))}, ManifestFault, ManifestHead,")
        if "RelativePath" in names:
            text = text.replace("from vfs.paths import ObjectKind, Path", "from vfs.paths import ObjectKind, Path, RelativePath")
        init.write_text(text.replace("__all__ = [", "__all__ = [\n" + "".join(f'    "{n}",\n' for n in names)))
        page.write_text(page.read_text() + "".join(f"\n::: vfs.{n}\n" for n in names))
        try:
            return f"{len(docs_export.export(work / 'src', work / 'documentation')['names'])} names exported"
        except docs_export.ExportError as refusal:
            return f"refused: {refusal}"


print("Skill alone:", exported_with(("Skill",)))
print("Skill and SkillResource:", exported_with(("Skill", "SkillResource")))
print("and RelativePath:", exported_with(("Skill", "SkillResource", "RelativePath")))
print("vfs.__version__ is in __all__:", "__version__" in vfs.__all__)
print("a class of vfs that opens with `async with`:", [n for n in vfs.__all__ if hasattr(getattr(vfs, n), "__aenter__") and inspect.isclass(getattr(vfs, n))])
