"""Where a factory module is looked for, and what an object with no `ranks_by_meaning` meets."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Protocol, runtime_checkable

from vfs.embedding import EmbeddingProvider, HashEmbeddingProvider

SCRIPT = Path(sys.executable).with_name("vfs")
ASK = "import importlib, sys\ntry:\n importlib.import_module('acme_vectors'); print('found')\nexcept ImportError: print('not found')"


@runtime_checkable
class Declared(EmbeddingProvider, Protocol):
    ranks_by_meaning: bool


def main() -> None:
    print("- the installed command's first line runs", SCRIPT.read_text().splitlines()[0][:2], "a file in the bin folder")
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "acme_vectors.py").write_text("")
        script = Path(folder, "bin", "like_vfs.py")
        script.parent.mkdir()
        script.write_text(ASK)
        for name, command, extra in (
            ("a script in another folder, as `vfs` is", [sys.executable, str(script)], {}),
            ("the same script with PYTHONPATH naming the folder", [sys.executable, str(script)], {"PYTHONPATH": folder}),
            ("python -m, as `python -m vfs.cli` is", [sys.executable, "-c", ASK], {}),
        ):
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | extra
            answer = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=30, check=True)
            print(f"- a module in the current folder, asked for by {name}: {answer.stdout.strip()}")
    print("- a provider without the member, against a protocol that has it:", isinstance(HashEmbeddingProvider(), Declared))


main()
