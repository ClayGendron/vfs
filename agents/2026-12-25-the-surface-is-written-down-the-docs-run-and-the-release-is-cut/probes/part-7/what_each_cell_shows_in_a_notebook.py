"""Run every page as a notebook would, and print each cell whose shown text is not the text the page states.

A notebook shows what a cell prints, and then the value of its last line when that line is an expression and is
not ``None``. The stated text is the ``text`` block that comes next with nothing but blank lines
between. Both sides lose their trailing newlines. A block with words between is counted apart and not compared.
Each value is shown twice over, by ``repr`` and by IPython's own printer, to learn whether the two ever differ.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import inspect
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from IPython.lib.pretty import pretty

import tests.documentation.test_page_fences as held
from tests.support.pages import fences
from tests.support.tokens import public_pem
from vfs import AsyncVirtualFileSystem, Outcome, VirtualFileSystem
from vfs.mcp_servers import owner as owner_module

FLAG = ast.PyCF_ALLOW_TOP_LEVEL_AWAIT
UNBUILT = "documentation/reference/planned-api/"
EXTRA = {
    "documentation/reference/python-api/authority.md": lambda: {"pem": public_pem()},
    "documentation/reference/programs.md": lambda: {"fs": AsyncVirtualFileSystem(), "alice": held.ALICE},
}


def cell(source: str, names: dict, runner: asyncio.Runner) -> tuple[str, object]:
    tree = ast.parse(source)
    last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    out = io.StringIO()
    value = None
    with contextlib.redirect_stdout(out):
        parts = [compile(tree, "<cell>", "exec", flags=FLAG, dont_inherit=True)]
        if last is not None:
            parts.append(compile(ast.Expression(last.value), "<cell>", "eval", flags=FLAG, dont_inherit=True))
        for code in parts:
            value = eval(code, names)
            if code.co_flags & inspect.CO_COROUTINE:
                value = runner.run(value)
    return out.getvalue(), value


def words_between(page: str) -> set[int]:
    """The place among the page's blocks of each block that has words before it, counted from the block before."""
    apart: set[int] = set()
    index, inside, words = 0, "", False
    for line in page.splitlines():
        mark = line.lstrip()[:3]
        if inside:
            if line.strip() == inside:
                index, inside, words = index + 1, "", False
        elif mark in ("```", "~~~"):
            inside = line.lstrip()[: len(line.lstrip()) - len(line.lstrip().lstrip(mark[0]))]
            if words:
                apart.add(index)
        elif line.strip():
            words = True
    return apart


def folder_of_files(at: Path) -> None:
    for name in ("README.md", "src/vfs/sync.py", ".github/workflows/test.yml"):
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        (at / name).write_text("class VirtualFileSystem:\n")
    for words in (["init", "-q"], ["add", "."]):
        subprocess.run(["git", "-C", str(at), *words], check=True, timeout=30)


def main() -> None:
    owner_module.open_mcp_client = held._in_process
    serve = sys.modules["vfs.mcp.serve"]
    serve._serve_stdio = serve._serve_http = held._served
    os.environ["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    cells = shown_and_stated = printers_differ = with_words = 0
    wrapped: dict[str, int] = {}
    for page in sorted((REPO / "documentation").rglob("*.md")):
        name = page.relative_to(REPO).as_posix()
        text = page.read_text(encoding="utf-8")
        blocks, apart = fences(text), words_between(text)
        if name.startswith(UNBUILT) or not any(b.language == "python" for b in blocks):
            continue
        names = dict(held._left_to_the_reader(name.removeprefix("documentation/")))
        names.update(EXTRA.get(name, dict)())
        if name.endswith("results.md"):
            names["fs"] = VirtualFileSystem()
            names["fs"].mkdir("/docs")
        said: list[str] = []
        opened: dict[int, object] = {}
        with tempfile.TemporaryDirectory() as folder, asyncio.Runner() as runner:
            os.chdir(folder)
            if name.endswith("load-a-folder-of-files.md"):
                folder_of_files(Path(folder) / "vfs")
            for index, block in enumerate(blocks):
                if block.language != "python":
                    continue
                cells += 1
                after = blocks[index + 1] if index + 1 < len(blocks) else None
                stated = after.body.rstrip("\n") if after is not None and after.language == "text" else None
                with_words += stated is not None and index + 1 in apart
                try:
                    printed, value = cell(block.body, names, runner)
                except BaseException as fault:
                    said.append(f"{block.heading}: RAISED {type(fault).__name__}: {str(fault)[:110]}")
                    continue
                for made in list(names.values()):
                    if isinstance(made, (AsyncVirtualFileSystem, VirtualFileSystem)):
                        opened[id(made)] = made
                shown = printed + ("" if value is None else repr(value))
                if value is not None and pretty(value) != repr(value):
                    printers_differ += 1
                    said.append(f"{block.heading}: IPython prints {type(value).__name__} otherwise than repr does")
                if stated is None:
                    continue
                if index + 1 in apart:
                    continue
                shown_and_stated += 1
                if shown.rstrip("\n") != stated:
                    kind = "nothing" if value is None else f"a value of type {type(value).__name__}"
                    same = ""
                    if isinstance(value, Outcome):
                        wrapped[name] = wrapped.get(name, 0) + 1
                        same = " (its str() is the stated text)" if str(value).rstrip("\n") == stated else f" (its str() is {str(value)[:230]!r})"
                    said.append(f"{block.heading}: printed {printed[:60]!r}, last line {kind}{same}; page states {stated[:60]!r}")
            for made in opened.values():
                if isinstance(made, AsyncVirtualFileSystem):
                    runner.run(made.close())
                else:
                    made.close()
            os.chdir(REPO)
        if said:
            print(f"- {name}")
            for line in said:
                print(f"    - {' '.join(line.split())}")
    print(f"- cells that end in an answer and state its text: {sum(wrapped.values())}, on {len(wrapped)} pages: {wrapped}")
    print(f"- cells run: {cells}; compared: {shown_and_stated}; text with words before it: {with_words}; values IPython prints otherwise: {printers_differ}", flush=True)
    os._exit(0)


main()
