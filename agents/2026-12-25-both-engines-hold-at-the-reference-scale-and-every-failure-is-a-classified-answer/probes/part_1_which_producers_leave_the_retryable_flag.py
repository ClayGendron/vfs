"""Which producers of an error of a transient kind leave the ``retryable`` flag at its default.

Parses every module of ``src/vfs`` and reads each direct ``classified(ErrorKind.<member>, ...)``
call whose kind has the retry class ``transient``. A call that picks its kind by an expression is
listed apart, since the member is not known without running it.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

from vfs.result_errors import KIND_CONTRACTS, ErrorKind, classified
from vfs.results.render import _error_line

SOURCE = Path(__file__).resolve().parents[3] / "src" / "vfs"
TRANSIENT = {kind.name for kind, contract in KIND_CONTRACTS.items() if contract.retry_class == "transient"}


def main() -> None:
    sites: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for file in sorted(SOURCE.rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "classified"):
                continue
            if not node.args:
                continue
            given = next((ast.unparse(k.value) for k in node.keywords if k.arg == "retryable"), "default")
            where = f"{file.relative_to(SOURCE)}:{node.lineno}"
            kind = node.args[0]
            if isinstance(kind, ast.Attribute) and ast.unparse(kind.value) == "ErrorKind":
                if kind.attr in TRANSIENT:
                    sites[kind.attr].append((where, "", given))
            else:
                sites["kind not written as a member"].append((where, f"{ast.unparse(kind)}: ", given))
    for kind, found in sorted(sites.items()):
        print(f"## {kind}: {len(found)} calls, {sum(g == 'default' for *_, g in found)} at the default")
        for where, chosen, given in found:
            print(f"  {where}  {chosen}{given}")
    print("## the line of three kinds built with the default flag")
    for kind in (ErrorKind.timeout, ErrorKind.backend_unavailable, ErrorKind.busy):
        error = classified(kind, detail="x")
        print(f"retryable={error.retryable} retry_class={error.retry_class}: {_error_line(error, [])}")


if __name__ == "__main__":
    main()
