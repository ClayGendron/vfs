"""A draft of scripts/public_surface.py: one self-contained line for each fact of the surface.

    uv run python <this file> [--source DIR] [--out FILE]

*--source* is read by Griffe alone, so a changed copy of src/ can be drawn. A default that is a name is worked out
in the running package. The draft reads private helpers of scripts/docs_export.py; the spec makes them public.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import importlib.util
import re
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import griffe

from vfs.cli import _build_main_parser
from vfs.mcp.line_tool import CLI_INPUT_SCHEMA, CLI_TOOL_NAME
from vfs.models.kernel_rows import build_kernel_tables
from vfs.models.rows import SCHEMA_FORMAT_VERSION, build_vfs_tables
from vfs.ops import AGENT_OPS

ROOT = Path(__file__).resolve().parents[4]
_spec = importlib.util.spec_from_file_location("docs_export", ROOT / "scripts" / "docs_export.py")
docs_export = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(docs_export)

# The name a caller imports each module by, and where the source holds it.
MODULES = {
    "vfs": "", "vfs.embedding": "embedding", "vfs.mcp": "mcp", "vfs.permissions": "permissions",
    "vfs.ranking": "storage.ranking", "vfs.rendering": "rendering", "vfs.rerank": "rerank", "vfs.storage": "storage",
}
SYNTAX_METHODS = {
    "__aenter__", "__aexit__", "__and__", "__bool__", "__call__", "__contains__", "__enter__", "__exit__",
    "__getitem__", "__iter__", "__len__", "__or__", "__sub__", "__truediv__",
}
PLAIN = (str, bytes, int, float, bool, type(None))
LINE_METHODS = docs_export._line_methods(ROOT / "src/vfs/ops.py")
VARIABLE = re.compile(r"VFS_[A-Z_]+")
HELP_DEFAULT = re.compile(r"\(default: ([^;)]+)")
CLOSED_CONSTRUCTORS = {"vfs.authority.Authority", "vfs.mcp.serve.HttpApp"}
kinds = griffe.ParameterKind
untyped: list[str] = []


def follow(member):
    return member.final_target if isinstance(member, griffe.Alias) else member


def exported(module: str, inside: str) -> dict[str, griffe.Object]:
    """What a module's ``__all__`` names. A submodule of the same name hides a function from Griffe: `vfs.mcp.serve`."""
    place = follow(package[inside]) if inside else package
    running = importlib.import_module(place.path)
    found = {}
    for name in sorted(map(str, place.exports)):
        target, live = follow(place.members[name]), getattr(running, name)
        if target.is_module and not isinstance(live, ModuleType):
            print(f"  {module}.{name} is read as {live.__module__}.{live.__qualname__}, and not as the submodule")
            target = package[f"{live.__module__}.{live.__qualname__}".removeprefix("vfs.")]
        found[name] = target
    return found


def is_plain(value) -> bool:
    if type(value) is tuple:
        return all(is_plain(part) for part in value)
    return type(value) in PLAIN


def constant_named(text: str, owner) -> griffe.Attribute | None:
    """The constant of the package that a bare name stands for, or ``None`` for a class, a function or an expression."""
    if not text.isidentifier():
        return None
    try:
        target = follow(package[owner.module.resolve(text).removeprefix("vfs.")])
    except (KeyError, griffe.NameResolutionError):
        return None
    return target if isinstance(target, griffe.Attribute) and target.value is not None else None


def default(expression, owner, *, alias: bool = False) -> str | None:
    """A default as a reader needs it: its value where that is plain, else what a constant it names is given.

    A private name is drawn ``...``, any other source as it is written, and an *alias* is not followed.
    """
    text = docs_export._clean_field_default(expression, owner)
    if text is None:
        return None
    try:
        value = eval(text, dict(vars(importlib.import_module(owner.module.path))))
    except Exception:
        return text
    if is_plain(value):
        return repr(value)
    if text.startswith("_"):
        return "..."
    constant = None if alias else constant_named(text, owner)
    return text if constant is None else default(constant.value, constant)


def function_lines(name: str, function: griffe.Function) -> list[str]:
    """The function's line and one for each argument; an overloaded one has a line for each overload instead."""
    word = "".join(f"{label} " for label in ("classmethod", "staticmethod", "async") if label in function.labels)
    if function.overloads:
        return [f"{word}{overload_line(name, one)}" for one in function.overloads]
    ordered, by_name = argument_texts(function)
    return [
        f"{word}{name}(...) -> {function.returns}",
        *(f"{name}({text})" for text in ordered),
        *(f"{name}(*, {text})" for text in by_name),
    ]


def overload_line(name: str, one: griffe.Function) -> str:
    ordered, by_name = argument_texts(one)
    return f"{name}({', '.join([*ordered, *(['*', *by_name] if by_name else [])])}) -> {one.returns} (overload)"


def argument_texts(function: griffe.Function) -> tuple[list[str], list[str]]:
    """The arguments a position can give, in order, and the ones given by name alone, sorted."""
    ordered, by_name = [], []
    for p in function.parameters:
        if p.name in ("self", "cls"):
            continue
        star = {kinds.var_positional: "*", kinds.var_keyword: "**"}.get(p.kind, "")
        text = f"{star}{p.name}" + (f": {p.annotation}" if p.annotation is not None else "")
        if not star and p.default is not None and (worked := default(p.default, function)) is not None:
            text += f" = {worked}"
        if p.kind is kinds.positional_only:
            text += ", /"
        if p.kind is kinds.keyword_only:
            by_name.append((p.name, text))
        else:
            ordered.append(text)
    return ordered, [text for _, text in sorted(by_name)]


def is_tuple(cls: griffe.Class) -> bool:
    return any(str(base).rpartition(".")[2] == "NamedTuple" for base in cls.bases)


def constructor_lines(name: str, cls: griffe.Class) -> tuple[list[str], set[str]]:
    """The constructor's argument lines, in the order they are given, and the names of those arguments."""
    if cls.path in CLOSED_CONSTRUCTORS:
        return [], set()
    for special in ("__init__", "__new__"):
        written = cls.members.get(special)
        if isinstance(written, griffe.Function):
            drawn = function_lines(name, written)
            return drawn if written.overloads else drawn[1:], {p.name for p in written.parameters}
    if not is_tuple(cls):
        return [], set()
    fields = [m for m in cls.members.values() if isinstance(m, griffe.Attribute) and "property" not in m.labels]
    lines = []
    for field in fields:
        worked = default(field.value, field) if field.value is not None else None
        lines.append(f"{name}({field.name}: {field.annotation}" + (f" = {worked})" if worked is not None else ")"))
    return lines, {field.name for field in fields}


def class_lines(name: str, cls: griffe.Class, listed: set[str]) -> list[str]:
    bases = [str(b) for b in cls.bases if not (p := getattr(b, "canonical_path", str(b))).startswith("vfs.") or p in listed or follow_path(p) in listed]
    lines = [f"class {name}({', '.join(bases)})" if bases else f"class {name}"]
    built, taken = constructor_lines(name, cls)
    lines += built
    found: dict[str, griffe.Object] = {}
    for place in [cls, *cls.mro()]:
        if place is not cls and (place.path in listed or not place.path.startswith("vfs.")):
            continue
        for key, member in place.members.items():
            shown = key in SYNTAX_METHODS or not key.startswith("_")
            if isinstance(member, griffe.Alias) or not shown or key in LINE_METHODS or key == "model_config":
                continue
            found.setdefault(key, member)
    for key, member in sorted(found.items()):
        lines += member_lines(f"{name}.{key}", member, on_constructor=key in taken)
    return lines


def follow_path(path: str) -> str:
    try:
        return follow(package[path.removeprefix("vfs.")]).path
    except Exception:
        return path


def member_lines(name: str, member, *, on_constructor: bool = False) -> list[str]:
    if isinstance(member, griffe.Function):
        return function_lines(name, member)
    if not isinstance(member, griffe.Attribute):
        return [f"class {name}"]
    text = f"{name}: {member.annotation}" if member.annotation is not None else name
    if "property" in member.labels:
        return [f"{text} (property)"]
    if not on_constructor and member.value is not None and "class-attribute" in member.labels:
        worked = default(member.value, member)
        if worked is not None:
            text += f" = {worked}"
    if text == name:
        untyped.append(name)
    return [text]


def alias_lines(name: str, target: griffe.Attribute) -> list[str]:
    try:
        tree = ast.parse(str(target.value), mode="eval").body
    except SyntaxError:
        tree = None
    if isinstance(tree, ast.Subscript) and isinstance(tree.value, ast.Name) and tree.value.id == "Literal":
        parts = tree.slice.elts if isinstance(tree.slice, ast.Tuple) else [tree.slice]
        return [f"{name} (one of)"] + sorted(f"{name} {ast.unparse(part)}" for part in parts)
    noted = f": {target.annotation}" if target.annotation is not None else ""
    return [f"{name}{noted} = {default(target.value, target, alias=True)}"]


parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path, default=ROOT / "src")
parser.add_argument("--out", type=Path)
args = parser.parse_args()
package = griffe.load("vfs", search_paths=[str(args.source)])
surface = {}
for module, inside in MODULES.items():
    surface[module] = exported(module, inside)
listed = {t.path for names in surface.values() for t in names.values() if not t.is_module}
first: dict[str, str] = {}
page: list[str] = []
counts = {}
for module, names in surface.items():
    lines: list[str] = []
    for name, target in names.items():
        if target.is_module:
            lines.append(f"module {name}")
        elif target.path in first:
            lines.append(f"{name} is {first[target.path]}")
        else:
            first[target.path] = f"{module}.{name}"
            if isinstance(target, griffe.Class):
                lines += class_lines(name, target, listed)
            elif isinstance(target, griffe.Function):
                lines += function_lines(name, target)
            else:
                lines += alias_lines(name, target)
    counts[module] = (len(names), len(lines))
    page += [f"## `{module}`", "", "```text", *lines, "```", ""]

rest: list[str] = []
command = _build_main_parser(prog="vfs", stdout=sys.stdout, stderr=sys.stderr)


def option_lines(words: str, options) -> list[str]:
    lines = []
    for option in options:
        if isinstance(option, argparse._SubParsersAction):
            for word, sub in option.choices.items():
                lines += [f"{words} {word}", *option_lines(f"{words} {word}", sub._actions)]
            continue
        spelled = "/".join(option.option_strings) or option.dest.upper()
        text = f"{words} {spelled}"
        if option.choices:
            text += f" ({'|'.join(option.choices)})"
        told = HELP_DEFAULT.search(option.help or "")
        if option.default not in (None, argparse.SUPPRESS, False):
            text += f" = {option.default}"
        elif told:
            text += f" = {told[1]}"
        variables = VARIABLE.findall(option.help or "")
        if variables:
            text += f" or {', '.join(variables)}"
        lines.append(text)
    return lines


rest += ["## The Command", "", *option_lines("vfs", command._actions), ""]
asked = []
for argument, shape in CLI_INPUT_SCHEMA["properties"].items():
    ending = " (required)" if argument in CLI_INPUT_SCHEMA["required"] else ""
    ending = f" = {shape['default']!r}" if "default" in shape else ending
    asked.append(f"{CLI_TOOL_NAME} {argument}: {shape['type']}{ending}")
tools = sorted([*AGENT_OPS, CLI_TOOL_NAME])
place = tools.index(CLI_TOOL_NAME) + 1
rest += ["## Tools Served over MCP", "", *tools[:place], *sorted(asked), *tools[place:], ""]
extras = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["optional-dependencies"]
rest += ["## Extras", "", *(f"vfs-py[{extra}]" for extra in sorted(extras)), ""]
tables = {**build_kernel_tables().metadata.tables, **build_vfs_tables().metadata.tables}
record = {n: t for n, t in sorted(tables.items()) if n.startswith(("vfs_call", "vfs_rights_history", "vfs_trash_history"))}
rest += ["## Tables Read with SQL", "", *(f"{n}.{c.name}" for n, t in record.items() for c in t.columns), ""]
rest += [f"stored format: {SCHEMA_FORMAT_VERSION}"]
text = "\n".join([*page, *rest]) + "\n"
if args.out:
    args.out.write_text(text, encoding="utf-8")
lines = text.splitlines()
print(f"{len(lines)} lines, {len(text.encode())} bytes, widest line {max(map(len, lines))}")
for module, (names, count) in counts.items():
    print(f"  {module}: {names} names, {count} lines")
print(f"  the rest: {len(rest)} lines")
print(f"attributes with neither a type nor a value: {len(untyped)} {untyped}")
doubled = {line for line in lines if line and lines.count(line) > 1 and not line.startswith("```")}
print(f"lines that stand twice: {len(doubled)} {sorted(doubled)[:5]}")
