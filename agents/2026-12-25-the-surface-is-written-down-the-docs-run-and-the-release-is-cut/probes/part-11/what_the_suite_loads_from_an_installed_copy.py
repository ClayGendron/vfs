"""Does the checkout's suite run against a vfs that is not the checkout's, and what tells the two apart?

The stand-in for an installed wheel is a copy of ``src/vfs`` beside a copy of its
``dist-info``, in a temporary folder put first on the path. Nothing is built or
installed. The argument is the folder to make the copy in, which must be absent.

    uv run --no-sync python <this file> <folder>
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
ASK = """
import importlib.metadata, json, pathlib, vfs, vfs._native
found = importlib.metadata.distribution("vfs-py")
module = pathlib.Path(vfs.__file__)
print("in src/", module.is_relative_to(pathlib.Path(%r) / "src"))
print("the file the distribution names", pathlib.Path(found.locate_file("vfs/__init__.py")).resolve() == module.resolve())
print("native beside it", pathlib.Path(vfs._native.__file__).parent == module.parent)
print("direct_url.json", found.read_text("direct_url.json"))
""" % str(REPO)
PLUGIN = """
import vfs, sys
def pytest_terminal_summary(terminalreporter):
    from pathlib import Path
    terminalreporter.write_line(f"vfs in src/: {Path(vfs.__file__).is_relative_to(%r)}")
    terminalreporter.write_line(f"src/ on sys.path before the copy: {sys.path.index(%r) < sys.path.index(%%r)}")
""" % (str(REPO / "src"), str(REPO / "src"))
NODES = {
    "sqlite": ["tests/storage/test_conformance.py::TestSqliteConformance", "-k", "test_write_then_read or grep"],
    "postgres": ["tests/shell/test_engines.py", "tests/storage/database/test_cli_postgres.py", "-m", "postgres"],
    "package": ["tests/test_package.py"],
}


def run(command: list[str], **environment: str) -> str:
    done = subprocess.run(
        command, cwd=REPO, env={**os.environ, **environment}, capture_output=True, text=True, timeout=280, check=False
    )
    return f"exit {done.returncode}\n{done.stdout}{done.stderr[-2000:] if done.returncode else ''}"


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True)
    installed = Path(sys.prefix) / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"
    shutil.copytree(REPO / "src" / "vfs", folder / "vfs", ignore=shutil.ignore_patterns("__pycache__"))
    (meta,) = installed.glob("vfs_py-*.dist-info")
    shutil.copytree(meta, folder / meta.name)
    (folder / "where_vfs_is.py").write_text(PLUGIN % str(folder))
    print("== the checkout's own environment\n" + run([sys.executable, "-c", ASK]))
    print("== the copy first on the path\n" + run([sys.executable, "-c", ASK], PYTHONPATH=str(folder)))
    for name, nodes in NODES.items():
        command = [sys.executable, "-m", "pytest", "-n", "0", "-q", "-p", "where_vfs_is", "-p", "no:cacheprovider"]
        said = run([*command, *nodes], PYTHONPATH=str(folder), VFS_TEST_POSTGRES_URL=URL)
        lines = [line for line in said.splitlines() if line.startswith(("exit", "vfs in", "src/ on", "FAILED", "E  "))]
        ends = [line.partition(" in ")[0] for line in said.splitlines() if " passed" in line and " in " in line]
        print(f"== pytest, {name}\n" + "\n".join([*lines, *ends]))


if __name__ == "__main__":
    main()
