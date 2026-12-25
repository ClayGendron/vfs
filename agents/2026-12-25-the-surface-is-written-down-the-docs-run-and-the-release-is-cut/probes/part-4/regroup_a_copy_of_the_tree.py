"""Regroup a copy of the tree as the spec decides it: `regroup_a_copy_of_the_tree.py COPY`, never the checkout.

It moves whole members and rewrites tables, and it edits no body. It is a check that the design holds, not the build:
docstrings, the tests and the pages are left as they are.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
assert not (ROOT / ".git").exists(), "give a copy of the tree, not a checkout"
SRC = ROOT / "src/vfs"

GROUPS: dict[str, dict[str, tuple[str, ...]]] = {
    "filesystem": {
        "SupportsFileRead": ("stat", "ls", "read"),
        "SupportsFileWrite": ("write", "mkdir", "delete", "move"),
        "SupportsCopy": ("copy",),
        "SupportsModes": ("chmod",),
    },
    "query": {
        "SupportsPatternSearch": ("glob", "grep"),
        "SupportsRankedSearch": ("search",),
        "SupportsTraversal": ("traverse",),
        "SupportsEdges": ("mkedge", "rmedge"),
    },
    "history": {
        "SupportsHistory": ("versions",),
        "SupportsAcceptBody": ("accept_body",),
        "SupportsTrash": ("restore", "destroy"),
    },
    "rights": {
        "SupportsGrants": ("grant", "revoke", "grants", "set_posture", "add_member", "remove_member"),
    },
    "derived": {"SupportsTree": ("tree",), "SupportsEdit": ("edit",)},
    "execution": {"SupportsExec": ("exec",)},
}
ORDER = [op for families in GROUPS.values() for ops in families.values() for op in ops]
FAMILY_OF = {op: family for families in GROUPS.values() for family, ops in families.items() for op in ops}
BANNER = re.compile(r"    # -+\n    # [^\n]*\n    # -+\n\n?")
BEFORE_THE_VERBS = ("shell_deadline_ms", "hop_budget", "keeps_homes", "default_authority")


def members(text: str, cls: str) -> tuple[list[str], int, int, dict[str, str], list[str]]:
    """The file's lines, the class body's span from its first member on, and each member's own lines by name."""
    lines = text.splitlines(keepends=True)
    [node] = [n for n in ast.parse(text).body if isinstance(n, ast.ClassDef) and n.name == cls]
    found: dict[str, str] = {}
    names: list[str] = []
    end = None
    start = 0
    for item in node.body:
        if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
            if end is None:
                start = end = min([item.lineno, *(d.lineno for d in item.decorator_list)]) - 1
            found[item.name] = "".join(lines[end : item.end_lineno])
            names.append(item.name)
            end = item.end_lineno
        else:
            assert end is None, (cls, "a member that is no method stands among the methods")
    assert end is not None
    return lines, start, end, found, names


def reorder_face(file: str, cls: str) -> None:
    path = SRC / file
    text = path.read_text()
    lines, start, end, chunks, names = members(text, cls)
    verbs = {*ORDER, "cli"}
    first = next(i for i, name in enumerate(names) if name in verbs)
    last = max(i for i, name in enumerate(names) if name in verbs)
    # A private helper goes with the verb it stands beneath; what stands after the last verb stays where it is.
    owner: dict[str, list[str]] = {}
    lead: list[str] = names[:first]
    now = ""
    for name in names[first : last + 1]:
        if name in verbs:
            now = name
            owner[now] = [name]
        elif name in BEFORE_THE_VERBS:
            lead.insert(lead.index("capabilities") + 1 + BEFORE_THE_VERBS.index(name), name)
        else:
            owner[now].append(name)
    if cls == "AsyncVirtualFileSystem":
        for name in ("_session_cli", "_with_saved_output"):
            assert name in owner["cli"]
    body: list[str] = []

    def put(name: str) -> None:
        body.append(
            "\n" + BANNER.sub("", chunks[name]).lstrip("\n") if name in names[first : last + 1] else chunks[name]
        )

    for name in lead:
        put(name)
    for group, families in GROUPS.items():
        title = f"public methods — {group}" if cls == "AsyncVirtualFileSystem" else group
        rule = "    # " + "-" * 67 + "\n"
        body.append(f"\n{rule}    # {title}\n{rule}")
        for op in [op for ops in families.values() for op in ops] + (["cli"] if group == "execution" else []):
            for name in owner[op]:
                put(name)
    for name in names[last + 1 :]:
        body.append(chunks[name])
    new = "".join(lines[:start]) + "".join(body) + "".join(lines[end:])
    before, after = members(text, cls)[3], members(new, cls)[3]
    strip = lambda chunk: BANNER.sub("", chunk).strip("\n")  # noqa: E731
    assert {k: strip(v) for k, v in before.items()} == {k: strip(v) for k, v in after.items()}, cls
    path.write_text(new)
    print(
        f"{file}: {cls}: {len(lines)} lines before, {len(new.splitlines())} after, {len(names)} members, no body changed"
    )


def rewrite_tables() -> None:
    path = SRC / "ops.py"
    text = path.read_text()
    literal = "Op = Literal[\n" + "".join(f'    "{op}",\n' for op in ORDER) + "]"
    text = re.sub(r"^Op = Literal\[\n.*?^\]", literal, text, count=1, flags=re.S | re.M)
    rows = dict(re.findall(r'^    "(\w+)": (Needs\(.*\)),$', text, flags=re.M))
    assert set(rows) == set(ORDER)
    table = "VERB_RUNGS: Final[dict[Op, Needs]] = {\n" + "".join(f'    "{op}": {rows[op]},\n' for op in ORDER) + "}"
    text = re.sub(r"^VERB_RUNGS: Final\[dict\[Op, Needs\]\] = \{\n.*?^\}", table, text, count=1, flags=re.S | re.M)
    groups = "OpGroup = Literal[" + ", ".join(f'"{g}"' for g in GROUPS) + "]\n\n"
    groups += "OP_GROUPS: Final[dict[OpGroup, tuple[Op, ...]]] = {\n"
    for group, families in GROUPS.items():
        groups += f'    "{group}": (' + "".join(f'"{op}", ' for ops in families.values() for op in ops) + "),\n"
    groups += "}\n\nSURFACE_ORDER: Final[tuple[Op, ...]] = tuple(op for ops in OP_GROUPS.values() for op in ops)\n\n"
    text = text.replace("MUTATING_OPS: Final", groups + "MUTATING_OPS: Final", 1)
    path.write_text(text)
    path = SRC / "steps.py"
    text = path.read_text()
    [block] = re.findall(r"^STEPS: Final\[dict\[Op, type\[Step\]\]\] = \{\n.*?^\}", text, flags=re.S | re.M)
    steps = dict(re.findall(r'^    "(\w+)": (\w+),$', block, flags=re.M))
    head = "STEPS: Final[dict[Op, type[Step]]] = {\n"
    path.write_text(text.replace(block, head + "".join(f'    "{op}": {steps[op]},\n' for op in ORDER) + "}"))


def split_families() -> None:
    path = SRC / "storage/protocol.py"
    text = path.read_text()
    methods: dict[str, str] = {}
    docs: dict[str, str] = {}
    for old in ("SupportsRead", "SupportsMutation"):
        lines, start, end, chunks, _names = members(text, old)
        methods |= chunks
        whole = "".join(lines[:end])
        block = whole[whole.index(f"@runtime_checkable\nclass {old}(") :]
        docs[old] = block
        text = text.replace(block, "", 1)
    new = ""
    for families in GROUPS.values():
        for family, ops in families.items():
            if f"class {family}(" in text:
                continue
            body = "\n".join(methods[op].strip("\n") + "\n" for op in ops)
            new += f'@runtime_checkable\nclass {family}(Protocol):\n    """The family of {", ".join(ops)}."""\n\n{body}\n\n'
    text = text.replace(
        "@runtime_checkable\nclass SupportsHistory(", new + "@runtime_checkable\nclass SupportsHistory(", 1
    )
    text = text.replace(
        "class StorageBackend(SupportsRead, Protocol)", "class StorageBackend(SupportsFileRead, Protocol)"
    )
    rows = "".join(
        f"    ({family}, frozenset({{" + ", ".join(f'"{op}"' for op in ops) + "})),\n"
        for families in GROUPS.values()
        for family, ops in families.items()
    )
    table = "_FAMILY_OPS: Final[tuple[tuple[type, frozenset[Op]], ...]] = (\n" + rows + ")"
    text = re.sub(r"^_FAMILY_OPS: .*?^\)", table, text, count=1, flags=re.S | re.M)
    path.write_text(text)

    path = SRC / "storage/dispatch.py"
    text = path.read_text()
    arms = re.compile(
        r'(            case "(\w+)":\n)(                if not isinstance\(storage, \w+\):\n                    return _backend_unsupported\(op\)\n)?'
    )

    def arm(match: re.Match[str]) -> str:
        family = FAMILY_OF[match[2]]
        if family == "SupportsFileRead":
            return match[1]
        return f"{match[1]}                if not isinstance(storage, {family}):\n                    return _backend_unsupported(op)\n"

    text = arms.sub(arm, text)
    names = "".join(f"    {name},\n" for name in sorted({*FAMILY_OF.values()} - {"SupportsFileRead"}))
    text = re.sub(r"    StorageBackend,\n(    Supports\w+,\n)+", "    StorageBackend,\n" + names, text, count=1)
    path.write_text(text)

    path = SRC / "storage/__init__.py"
    text = path.read_text()
    added = ("SupportsCopy", "SupportsEdges", "SupportsEdit", "SupportsFileRead", "SupportsFileWrite", "SupportsTrash")
    text = text.replace("    SupportsMutation,\n", "").replace('    "SupportsMutation",\n', "")
    text = text.replace("    SupportsRead,\n", "".join(f"    {n},\n" for n in (*added, "SupportsTree")))
    text = text.replace('    "SupportsRead",\n', "".join(f'    "{n}",\n' for n in (*added, "SupportsTree")))
    path.write_text(text)
    for name in ("mounts.py", "storage/slicing.py"):
        path = SRC / name
        text = re.sub(r"\bSupportsRead\b", "SupportsFileRead", path.read_text())
        path.write_text(text.replace("implement the read family", "implement the file read family"))


def widen_the_test_protocols() -> None:
    """Name the five families in place of the one in the tests' composite protocols, so the types can be checked."""
    five = "SupportsFileWrite, SupportsCopy, SupportsEdges, SupportsTrash, SupportsTree, SupportsEdit"
    names = (
        "storage_contract",
        "grants_contract",
        "vid_contract",
        "mode_contract",
        "derived_contract",
        "oracles/derived",
    )
    for name in names:
        path = ROOT / f"tests/support/{name}.py"
        text = re.sub(r"\bSupportsMutation\b", five, path.read_text())
        path.write_text(re.sub(r"\bSupportsRead\b", "SupportsFileRead", text))


for file, cls in (
    ("base.py", "AsyncVirtualFileSystem"),
    ("sync.py", "VirtualFileSystem"),
    ("session.py", "AsyncSession"),
    ("sync_session.py", "Session"),
):
    reorder_face(file, cls)
rewrite_tables()
split_families()
widen_the_test_protocols()
print("families:", sum(len(families) for families in GROUPS.values()), "ops:", len(ORDER))
