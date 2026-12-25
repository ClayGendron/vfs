"""What the amended draft shows of the changes the first review tried, and which constructors it leaves undrawn.

    uv run python <this file> [--keep DIR]

Each case edits a copy of src/vfs, which is both read and imported, and prints the lines removed and added. The
copy first gets the sixteen annotations of the spec; *--keep* leaves it in DIR so that a type checker can read it.
"""

from __future__ import annotations

import argparse
import difflib
import importlib
import importlib.util
import inspect
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel

from vfs.serve_options import checked_serve_options, serve_parser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DRAFT = HERE / "draft_public_surface.py"

ANNOTATED = {
    "base.py": [("self.name = name", "self.name: str | None = name"), ("self.title = title", "self.title: str | None = title"),
                ("self.description = description", "self.description: str | None = description")],
    "storage/backends/database/backend.py": [
        ("self.name = name", "self.name: str = name"),
        ("self.description = description or", "self.description: str = description or")],
    "exceptions.py": [("self.result = result", "self.result: Outcome | None = result")],
    "embedding/hashing.py": [("self.dimension = ", "self.dimension: int = "), ("self.model_id = ", "self.model_id: str = ")],
    "embedding/langchain.py": [("self.dimension = ", "self.dimension: int = "), ("self.model_id = ", "self.model_id: str = ")],
    "embedding/model2vec.py": [("self.dimension = ", "self.dimension: int = "), ("self.model_id = ", "self.model_id: str = ")],
    "embedding/openai.py": [("self.dimension = ", "self.dimension: int = "), ("self.model_id = ", "self.model_id: str = ")],
    "storage/ranking.py": [("self.k = k", "self.k: int = k"),
                           ("self.chunks_per_entry = chunks_per_entry", "self.chunks_per_entry: int | None = chunks_per_entry")],
}
EDITS = {
    "two fields of a NamedTuple swapped, ByteRange": ("ops.py", "SWAP", ""),
    "the argument of a __new__ renamed, Path": ("paths.py", "def __new__(cls, value: str) -> Path:", "def __new__(cls, text: str) -> Path:"),
    "an overload's answer changed, Rows[...] by slice": ("results/envelope.py", "index: slice) -> tuple[R, ...]: ...", "index: slice) -> list[R]: ..."),
    "an argument of the cli tool renamed": ("mcp/line_tool.py", '"timeout_ms": {"type"', '"deadline_ms": {"type"'),
    "an argument of the cli tool made required": ("mcp/line_tool.py", '"required": ["line"]', '"required": ["line", "timeout_ms"]'),
    "a default that only the help states": ("serve_options.py", "(default: 8000)", "(default: 9000)"),
    "a type of an attribute": ("storage/ranking.py", "self.k: int = k", "self.k: float = k"),
    "a value added to TRAIT_VALUES": ("storage/protocol.py", '"replay": frozenset({"keyed"})', '"replay": frozenset({"keyed", "held"})'),
    "an argument widened": ("mcp/auth.py", "        public_key: bytes,\n", "        public_key: bytes | str,\n"),
}


def draw(source: Path, out: Path) -> tuple[list[str], str]:
    done = subprocess.run([sys.executable, str(DRAFT), "--source", str(source), "--out", str(out)],
                          capture_output=True, text=True, timeout=300, check=False,
                          env={**os.environ, "PYTHONPATH": str(source)})
    if done.returncode:
        return [f"REFUSED {done.stderr.strip().splitlines()[-1]}"], done.stdout
    return out.read_text().splitlines(), done.stdout


def changed(before: list[str], after: list[str]) -> list[str]:
    drawn = difflib.unified_diff(before, after, lineterm="", n=0)
    return [line for line in drawn if line[0] in "+-" and line[:3] not in ("+++", "---")]


options = argparse.ArgumentParser()
options.add_argument("--keep", type=Path)
keep = options.parse_args().keep
work = keep or Path(tempfile.mkdtemp())
vfs = work / "src" / "vfs"
shutil.copytree(ROOT / "src" / "vfs", vfs, ignore=shutil.ignore_patterns("__pycache__"))
plain, said = draw(work / "src", work / "plain.txt")
print(*[line for line in said.splitlines() if "neither" in line or "twice" in line or "bytes" in line], sep="\n")
for file, pairs in ANNOTATED.items():
    text = (vfs / file).read_text()
    for old, new in pairs:
        assert text.count(old) == 1, (file, old, text.count(old))
        text = text.replace(old, new)
    (vfs / file).write_text(text)
before, said = draw(work / "src", work / "before.txt")
print("with the sixteen annotated:", *[line for line in said.splitlines() if "neither" in line])
print(*[f"    {line}" for line in changed(plain, before) if line[0] == "+"], sep="\n")
for what, (file, old, new) in EDITS.items():
    path = vfs / file
    kept = path.read_text()
    if old == "SWAP":
        edited = re.sub(r"(    offset: int\n)((?:.*\n)*?)(    length: int\n)", r"\3\2\1", kept, count=1)
    else:
        edited = kept.replace(old, new)
        if "__new__" in old:
            edited = edited.replace("resolved = resolve_path(value)", "resolved = resolve_path(text)")
    if edited == kept:
        print(f"\n{what}: the text is not in {file}")
        continue
    path.write_text(edited)
    lines = changed(before, draw(work / "src", work / "after.txt")[0])
    path.write_text(kept)
    print(f"\n{what}: {sum(l[0] == '-' for l in lines)} removed, {sum(l[0] == '+' for l in lines)} added")
    print(*[f"    {line[:190]}" for line in lines[:6]], sep="\n")

# Each listed class whose running constructor takes arguments and that has no constructor line of its own.
page = set(before)
undrawn: dict[str, list[str]] = {}
for name in ("vfs", "vfs.embedding", "vfs.mcp", "vfs.permissions", "vfs.storage.ranking", "vfs.rendering", "vfs.rerank", "vfs.storage"):
    module = importlib.import_module(name)
    for exported in module.__all__:
        cls = getattr(module, exported)
        if not inspect.isclass(cls) or any(line.startswith(f"{exported}(") for line in page):
            continue
        if not any(line.startswith(f"class {exported}") for line in page):
            continue
        try:
            takes = [p for p in inspect.signature(cls).parameters.values()]
        except (TypeError, ValueError):
            continue
        if not takes:
            continue
        maker = next((b for b in cls.__mro__ if "__init__" in vars(b) or "__new__" in vars(b)), object)
        kind = ("protocol" if getattr(cls, "_is_protocol", False) else "pydantic model" if issubclass(cls, BaseModel)
                else f"takes it from {maker.__module__}.{maker.__qualname__}" if maker is not cls else "ITS OWN, UNDRAWN")
        undrawn.setdefault(kind, []).append(exported)
print("\nlisted classes whose running constructor takes arguments and that have no constructor line of their own:")
for kind, names in sorted(undrawn.items()):
    print(f"  {kind}: {len(names)}: {', '.join(names[:12])}")

line = serve_parser(prog="vfs", stdout=sys.stdout, stderr=sys.stderr).parse_args(
    ["--url", "sqlite+aiosqlite://", "--transport", "http", "--issuer", "i", "--audience", "a", "--public-key", "k.pem"])
used = checked_serve_options(line).transport
print(f"\nwhat serve uses when they are left out: host {used.host}, port {used.port}, leeway {used.leeway}")
if keep is None:
    shutil.rmtree(work)
