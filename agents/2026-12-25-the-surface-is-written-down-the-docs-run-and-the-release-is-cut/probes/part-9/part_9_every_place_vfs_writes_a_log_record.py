"""List every call that writes a log record in src/vfs, read from the syntax tree.

Run: timeout 60 uv run python <this file>
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

LEVELS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
ROOT = Path(__file__).resolve().parents[4]


def is_logger(node: ast.expr) -> bool:
    name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
    return "log" in name.lower()


counts: Counter[str] = Counter()
modules: set[str] = set()
print("| Place | Level | Message and arguments |")
print("|---|---|---|")
for path in sorted((ROOT / "src/vfs").rglob("*.py")):
    tree = ast.parse(path.read_text())
    rel = path.relative_to(ROOT)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr == "getLogger":
            arg = ast.unparse(node.args[0]) if node.args else "(root)"
            print(f"| {rel}:{node.lineno} | getLogger | {arg} |")
            continue
        if node.func.attr in LEVELS and is_logger(node.func.value):
            shown = ", ".join([ast.unparse(a) for a in node.args] + [f"{k.arg}={ast.unparse(k.value)}" for k in node.keywords])
            shown = shown.replace("|", "\\|").replace("\n", " ")
            print(f"| {rel}:{node.lineno} | {node.func.attr} | `{shown}` |")
            counts[node.func.attr] += 1
            modules.add(str(rel))
print()
print(f"{sum(counts.values())} calls in {len(modules)} modules: {dict(sorted(counts.items()))}")
