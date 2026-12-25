"""List each class of `tests/` whose own body holds every method of a new family but not all ten writing methods."""

from __future__ import annotations

import ast
from pathlib import Path

NEW = {
    "SupportsFileWrite": {"write", "mkdir", "delete", "move"},
    "SupportsCopy": {"copy"},
    "SupportsEdges": {"mkedge", "rmedge"},
    "SupportsTrash": {"restore", "destroy"},
    "SupportsTree": {"tree"},
    "SupportsEdit": {"edit"},
}
TEN = set().union(*NEW.values()) - {"tree"}
METHOD = ast.FunctionDef | ast.AsyncFunctionDef

print("# Which test classes hold a whole new family and not all ten writing methods\n")
for path in sorted(Path("tests").rglob("*.py")):
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.ClassDef):
            continue
        own = {item.name for item in node.body if isinstance(item, METHOD)}
        held = [family for family, methods in NEW.items() if methods <= own]
        if held and not own >= TEN:
            bases = [ast.unparse(base) for base in node.bases]
            print(f"- {path}:{node.lineno} {node.name}({', '.join(bases)}): {', '.join(held)}")
