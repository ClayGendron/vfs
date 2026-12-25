"""What a drawn page shows of each kind of change, what it misses, and whether the running package agrees with it.

    uv run python <this file>

Each case edits a copy of src/vfs, draws the page from the copy, and prints the lines removed and added.
"""

from __future__ import annotations

import difflib
import importlib
import importlib.util
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import griffe

COLUMN = "previous_level"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DRAFT = HERE / "draft_public_surface.py"
spec = importlib.util.spec_from_file_location("docs_export", ROOT / "scripts" / "docs_export.py")
docs_export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs_export)



def draw(source: Path, out: Path) -> list[str]:
    """The lines drawn with *source* read by Griffe and imported as the running package too."""
    done = subprocess.run([sys.executable, str(DRAFT), "--source", str(source), "--out", str(out)],
                          capture_output=True, text=True, timeout=300, check=False,
                          env={**os.environ, "PYTHONPATH": str(source)})
    if done.returncode:
        return [f"REFUSED {done.stderr.strip().splitlines()[-1]}"]
    return out.read_text().splitlines()


with tempfile.TemporaryDirectory() as folder:
    work = Path(folder)
    shutil.copytree(ROOT / "src" / "vfs", work / "src" / "vfs", ignore=shutil.ignore_patterns("__pycache__"))
    before = draw(work / "src", work / "before.txt")
    print("the page drawn twice from one source is the same:", before == draw(work / "src", work / "again.txt"))
    edits = {
        "a field of a row removed": ("models/entry.py", "    range_verified: bool | None = None\n", ""),
        "an error kind's word changed": ("result_errors.py", 'read_only = "vfs.read_only"', 'read_only = "vfs.readonly"'),
        "an argument renamed on every face, mkdir's parents": ("sync.py", "parents: bool = False", "ancestors: bool = False"),
        "a name taken out of vfs.storage alone": ("storage/__init__.py", '    "TRAIT_VALUES",\n', ""),
        "a column renamed": ("models/rows.py", None, None),
        "the value of a constant that is a default": ("ops.py", "TRAVERSE_LIMIT_DEFAULT: Final = 128", "TRAVERSE_LIMIT_DEFAULT: Final = 64"),
    }
    for what, (file, old, new) in edits.items():
        path = work / "src" / "vfs" / file
        kept = path.read_text()
        if old is None:
            old = '"' + COLUMN + '"'
            new = '"' + COLUMN + '_renamed"'
        if old not in kept:
            print(f"\n{what}: the text is not in {file}")
            continue
        path.write_text(kept.replace(old, new))
        after = draw(work / "src", work / "after.txt")
        path.write_text(kept)
        changed = [line for line in difflib.unified_diff(before, after, lineterm="", n=0) if line[0] in "+-" and line[:3] not in ("+++", "---")]
        print(f"\n{what}: {sum(l[0] == '-' for l in changed)} removed, {sum(l[0] == '+' for l in changed)} added")
        for line in changed[:6]:
            print(f"    {line[:150]}")

# The running package beside the source: every function and constructor of the surface, argument by argument.
loaded = griffe.load("vfs", search_paths=[str(ROOT / "src")])
MODULES = ("", "embedding", "mcp", "permissions", "storage.ranking", "rendering", "rerank", "storage")


def follow(member):
    return member.final_target if isinstance(member, griffe.Alias) else member


counts = {"functions": 0, "constructors": 0}
differ: list[str] = []
seen: set[str] = set()


def args_of(function) -> list[tuple[str, str]]:
    return [(p.name, p.kind.value.replace("positional or keyword", "either")) for p in function.parameters if p.name not in ("self", "cls")]


def live_args(live) -> list[tuple[str, str]]:
    return [(p.name, p.kind.description.replace("positional or keyword", "either")) for p in inspect.signature(live).parameters.values() if p.name not in ("self", "cls")]


for module in MODULES:
    place = follow(loaded[module]) if module else loaded
    running = importlib.import_module(place.path)
    for name in map(str, place.exports):
        target = follow(place.members[name])
        if not hasattr(running, name):
            differ.append(f"{place.path}.{name} does not import")
        if target.is_module and inspect.isfunction(getattr(running, name)):
            target = loaded[f"{target.path}.{name}".removeprefix("vfs.")]
        if target.path in seen or target.is_module:
            continue
        seen.add(target.path)
        live = getattr(running, name)
        if isinstance(target, griffe.Function):
            counts["functions"] += 1
            if args_of(target) != live_args(live):
                differ.append(f"{target.path}: {args_of(target)} / {live_args(live)}")
        if not isinstance(target, griffe.Class):
            continue
        for key, member in target.members.items():
            if not isinstance(member, griffe.Function) or (key.startswith("_") and key != "__init__"):
                continue
            if "property" in member.labels:
                continue
            counts["constructors" if key == "__init__" else "functions"] += 1
            thing = live if key == "__init__" else inspect.getattr_static(live, key)
            thing = thing.__func__ if isinstance(thing, (classmethod, staticmethod)) else thing
            try:
                if args_of(member) != live_args(thing):
                    differ.append(f"{target.path}.{key}: source {args_of(member)} / running {live_args(thing)}")
            except (TypeError, ValueError) as error:
                differ.append(f"{target.path}.{key}: {error}")
print(f"\nthe running package beside the source: {counts}, {len(differ)} differ")
for line in differ[:30]:
    print(f"    {line[:300]}")
