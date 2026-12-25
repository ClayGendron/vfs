"""Every literal construction of a row, an answer or a part of one, under ``src/`` and ``tests/`` and in the docs' fences.

Counts the calls, prints each that names a keyword its model lacks, and counts those that pass ``**``, which only a run
can judge. Reads files and changes nothing. Run: ``timeout 120 uv run python <this file>``.
"""

from __future__ import annotations

import ast
import re
import textwrap
from collections import Counter
from pathlib import Path

from vfs.models import entry
from vfs.models.edge import Edge
from vfs.results import execution, grants, maintenance
from vfs.results.envelope import Outcome, Rows
from vfs.results.graph import Graph
from vfs.results.ranking import Ranking
from vfs.results.versions import Versions

ROOT = Path(__file__).resolve().parents[4]
FENCE = re.compile(r"^( *)```python[^\n]*\n(.*?)^\1```", re.S | re.M)
ROWS = [getattr(entry, n) for n in ("EntryRow Change VersionRow GrepHit SearchHit Node EdgeRow EdgeChange GrepLine SearchRegion Row").split()]
PARTS = [grants.Grant, grants.Membership, grants.RelabelReport, execution.SavedStream, execution.SavedBlock]
PARTS += [maintenance.RenderingReport, maintenance.EmbeddingReport, maintenance.RetentionReport]
ANSWERS = [Outcome, Rows, Ranking, Versions, Graph, grants.Grants, grants.Rungs, maintenance.Maintenance, execution.Run]
MODELS = {m.__name__: m for m in [entry.Entry, Edge, *ROWS, *PARTS, *ANSWERS]}


def named(call: ast.Call) -> str | None:
    """The model a call builds, whether spelled ``Rows(...)``, ``Rows[EntryRow](...)`` or ``x.Rows(...)``."""
    func = call.func.value if isinstance(call.func, ast.Subscript) else call.func
    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
    return name if name in MODELS else None


def validated(call: ast.Call) -> tuple[str, set[str]] | None:
    """The model and the literal keys of a ``Model.model_validate({...})``, or ``None`` for any other call."""
    if not isinstance(call.func, ast.Attribute) or call.func.attr != "model_validate" or not call.args:
        return None
    owner = call.func.value.value if isinstance(call.func.value, ast.Subscript) else call.func.value
    if not isinstance(owner, ast.Name) or owner.id not in MODELS or not isinstance(call.args[0], ast.Dict):
        return None
    return owner.id, {k.value for k in call.args[0].keys if isinstance(k, ast.Constant)}


def sources() -> list[tuple[str, str]]:
    found = [(str(p.relative_to(ROOT)), p.read_text()) for d in ("src", "tests") for p in sorted((ROOT / d).rglob("*.py"))]
    for page in [ROOT / "README.md", *sorted((ROOT / "documentation").rglob("*.md"))]:
        for number, fence in enumerate(FENCE.finditer(page.read_text())):
            found.append((f"{page.relative_to(ROOT)}#fence{number}", textwrap.dedent(fence.group(2))))
    return found


literal: Counter[str] = Counter()
spread: Counter[str] = Counter()
unparsed = 0
mappings = 0
lacking: list[str] = []
spread_in_src: list[str] = []
for where, text in sources():
    try:
        tree = ast.parse(text)
    except SyntaxError:
        unparsed += 1
        continue
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (mapped := validated(node)) is not None:
            mappings += 1
            if unknown := mapped[1] - MODELS[mapped[0]].model_fields.keys():
                lacking.append(f"{where}:{node.lineno} {mapped[0]}.model_validate({', '.join(sorted(unknown))}:)")
        if not isinstance(node, ast.Call) or (name := named(node)) is None:
            continue
        literal[name] += 1
        if any(k.arg is None for k in node.keywords):
            spread[name] += 1
            if where.startswith("src"):
                spread_in_src.append(f"{where}:{node.lineno} {name}")
        unknown = {k.arg for k in node.keywords if k.arg} - MODELS[name].model_fields.keys()
        if unknown:
            lacking.append(f"{where}:{node.lineno} {name}({', '.join(sorted(unknown))}=)")
print(f"sources that do not parse: {unparsed}")
print("model: constructions, of them with **")
for name in sorted(literal):
    print(f"- {name}: {literal[name]}, {spread[name]}")
print(f"total: {sum(literal.values())}, with ** {sum(spread.values())}")
print(f"model_validate of a literal mapping: {mappings}")
print(f"constructions under src with **: {spread_in_src}")
print(f"constructions that name a keyword the model lacks: {len(lacking)}")
for line in lacking:
    print(f"- {line}")
