"""The Python import statement kernel's oracle.

A reading of the same rows by the standard library's ``ast`` module: one
row per ``import`` or ``from`` statement at any depth, in source order,
with its module paths, imported names, count of leading dots and the
statement's own text folded to one bounded line. An alias is dropped; a
future import is a ``from`` import of ``__future__``. Python refuses a body
it cannot parse whole and normalises identifiers, where the engine skips
only the broken statement and keeps identifiers as written, so the parity
bodies stay inside what both read alike and the engine is the referee
outside it.
"""

from __future__ import annotations

import ast
from typing import NamedTuple

from tests.support.oracles.links import fold_line


class PythonImport(NamedTuple):
    modules: list[str]
    names: list[str]
    level: int
    context: str


def python_imports(content: str) -> list[PythonImport]:
    tree = ast.parse(content)
    statements = [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]
    statements.sort(key=lambda node: (node.lineno, node.col_offset))
    return [_row(content, node) for node in statements]


def _row(content: str, node: ast.Import | ast.ImportFrom) -> PythonImport:
    context = fold_line(ast.get_source_segment(content, node) or "")
    names = [alias.name for alias in node.names]
    if isinstance(node, ast.Import):
        return PythonImport(names, [], 0, context)
    return PythonImport([node.module or ""], names, node.level, context)
