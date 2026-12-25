"""The side each producer of a transient kind takes once the flag's default follows the kind, checked against the tree.

``FALSE``, ``MOVED`` and ``CHOSEN`` below are the sides of part 2. The probe parses ``src/vfs``, finds each
``classified`` call whose kind is transient or not written as a member and which passes no flag, and prints its side,
its enclosing function and whether it builds an advisory. It fails if a listed place holds no such call.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

from vfs.result_errors import KIND_CONTRACTS

SOURCE = Path(__file__).resolve().parents[4] / "src" / "vfs"
TRANSIENT = {kind.name for kind, contract in KIND_CONTRACTS.items() if contract.retry_class == "transient"}
DB = "storage/backends/database/"

FALSE = {
    "cursor.py:218", "kernel_store/store.py:766", "kernel_store/store.py:839", "mounts.py:773", f"{DB}core.py:255",
    "sync.py:1086", "sync.py:1095", "sync.py:1104", "base.py:6432", "base.py:1439", "kernel_store/sessions.py:554",
    "kernel_store/sessions.py:803", "kernel_store/sessions.py:806", "kernel_store/store.py:395", "pairs.py:672",
    "programs/caller_files.py:1023", "views.py:154", "views.py:157", "tool_input.py:709", f"{DB}embed.py:664",
    f"{DB}engine.py:431", f"{DB}engine.py:992", f"{DB}indexing.py:330", f"{DB}integrity.py:240",
    f"{DB}point_reads.py:358", f"{DB}signals.py:232", "base.py:3827", "tool_context.py:2156",
}  # fmt: skip
MOVED = {
    "kernel_store/store.py:1072": "deployment", f"{DB}engine.py:598": "deployment", f"{DB}engine.py:637": "deployment",
    f"{DB}schemas.py:167": "deployment", f"{DB}schemas.py:173": "deployment", f"{DB}schemas.py:186": "deployment",
    f"{DB}schemas.py:204": "deployment", f"{DB}engine.py:729": "corrupt",
}  # fmt: skip
CHOSEN = {
    "storage/dispatch.py:145": "the op only reads",
    "tool_input.py:314": "the call never started",
    "shell/budgets.py:254": "the line never started",
    "shell/budgets.py:256": "the line never started",
    "programs/words.py:300": "not stopped part way",
    **dict.fromkeys(
        ("mcp_servers/batch.py:180", "mcp_servers/batch.py:337", "mcp_servers/call.py:356", "mcp_servers/call.py:417",
         "mcp_servers/call.py:493", "mcp_servers/directory.py:529", "mcp_servers/directory.py:1038",
         "mcp_servers/fanout.py:851", "tool_edges.py:306"), "the carrier's own flag"),
}  # fmt: skip


def main() -> None:
    found: dict[str, tuple[str, str, str]] = {}
    for file in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(file.read_text())
        homes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "classified"):
                continue
            given = {k.arg for k in node.keywords}
            if not node.args or "retryable" in given:
                continue
            kind = ast.unparse(node.args[0])
            member = kind.removeprefix("ErrorKind.")
            if kind.startswith("ErrorKind.") and member.isidentifier() and member not in TRANSIENT:
                continue
            inner = [h.name for h in homes if h.lineno <= node.lineno <= (h.end_lineno or 0)]
            advisory = "advisory" if "severity" in given else ""
            found[f"{file.relative_to(SOURCE)}:{node.lineno}"] = (member, inner[-1] if inner else "", advisory)
    listed = FALSE | MOVED.keys() | CHOSEN.keys()
    assert not listed - found.keys(), listed - found.keys()
    tally: Counter[str] = Counter()
    for where, (kind, home, advisory) in found.items():
        side = "False" if where in FALSE else MOVED.get(where) or CHOSEN.get(where) or "default"
        tally[side] += 1
        print(f"{side:26} {where:45} {kind[:40]:40} {home} {advisory}")
    print(f"{len(found)} calls pass no flag:", dict(tally))
    print("of them build an advisory:", sum(bool(a) for *_, a in found.values()))


if __name__ == "__main__":
    main()
