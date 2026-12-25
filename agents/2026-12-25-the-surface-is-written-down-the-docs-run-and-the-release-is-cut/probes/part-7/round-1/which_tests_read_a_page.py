"""Name every test that reads a page, by the rule of the lint on the marker, and show what the rule catches.

A test reads a page when its body, a parameter it names, or a constant or a function of its module that it names,
directly or through another, holds one of these: a string equal to ``documentation`` or ``examples``, a string that
begins ``documentation/`` or ``examples/``, or ``REPO / "README.md"`` (or ``ROOT``).
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
FOLDERS = ("documentation", "examples")


def holds(node: ast.AST) -> bool:
    for part in ast.walk(node):
        if isinstance(part, ast.Constant) and isinstance(part.value, str):
            if part.value in FOLDERS or part.value.startswith(tuple(f"{name}/" for name in FOLDERS)):
                return True
        if isinstance(part, ast.BinOp) and isinstance(part.left, ast.Name) and part.left.id in ("REPO", "ROOT"):
            if isinstance(part.right, ast.Constant) and part.right.value == "README.md":
                return True
    return False


def named(node: ast.AST) -> set[str]:
    found = {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}
    found |= {part.arg for part in ast.walk(node) if isinstance(part, ast.arg)}
    return found | {part.attr for part in ast.walk(node) if isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name) and part.value.id in ("self", "cls")}


def marked(nodes: list[ast.expr]) -> bool:
    return any("mark.pages" in ast.unparse(node) for node in nodes)


def read(source: str) -> tuple[list[str], list[str]]:
    """Every test of *source* that reads a page, and those of them that bear no marker."""
    tree = ast.parse(source)
    whole = False
    known: dict[str, ast.AST] = {}
    tests: list[tuple[str, ast.AST, bool]] = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name):
                    known[target.id] = node
                    whole |= target.id == "pytestmark" and node.value is not None and marked([node.value])
        for held in [node, *(node.body if isinstance(node, ast.ClassDef) else [])]:
            if isinstance(held, (ast.FunctionDef, ast.AsyncFunctionDef)):
                known[held.name] = held
                if held.name.startswith("test"):
                    tests.append((held.name, held, marked(held.decorator_list)))
    reads, bare = [], []
    for name, node, has in tests:
        seen, waiting, hit = set(), [node], False
        while waiting and not hit:
            at = waiting.pop()
            hit = holds(at)
            for other in named(at) & known.keys() - seen:
                seen.add(other)
                waiting.append(known[other])
        if hit:
            reads.append(name)
            if not has and not whole:
                bare.append(name)
    return reads, bare


TWO = '''
import pytest
PAGE = (REPO / "documentation/a.md").read_text()
def _said():
    return PAGE
@pytest.mark.pages
def test_one():
    assert PAGE
def test_two():
    assert _said()
def test_three():
    assert 1
'''


def main() -> None:
    print(f"- of a module of three tests, where two read a page and one of the two is marked: reads {read(TWO)[0]}, caught {read(TWO)[1]}")
    whole = TWO.replace("import pytest\n", "import pytest\npytestmark = pytest.mark.pages\n")
    print(f"- the same module with a module's mark: caught {read(whole)[1]}")
    files: Counter[str] = Counter()
    for path in sorted((REPO / "tests").rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        reads, _ = read(source)
        if reads:
            total = sum(line.lstrip().startswith(("def test", "async def test")) for line in source.splitlines())
            files[str(path.relative_to(REPO))] = len(reads)
            print(f"- `{path.relative_to(REPO)}`: {len(reads)} of {total} tests: {', '.join(reads) if len(reads) < 9 else 'most of the file'}")
    print(f"- in all: {sum(files.values())} tests in {len(files)} files")


main()
